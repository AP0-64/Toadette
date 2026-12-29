"""Traductions : un fichier par langue dans bot/locales (fr.json, en.json, es-ES.json…).

Ajouter une langue = ajouter un fichier, nommé avec le code de langue de Discord. Il est
détecté tout seul au démarrage, y compris par /toadette langue. Les clés sont les mêmes
partout ; l'anglais est la référence : une clé absente ailleurs est affichée en anglais,
avec un avertissement dans les logs.

Une valeur est :
- un texte, avec des variables nommées : "Sondages postés à {time}."
- un objet, pour un pluriel choisi selon {count} : {"one": "…", "other": "…"}
  (formes CLDR de la langue : zero, one, two, few, many, other)
- une liste : mots acceptés à la saisie (input.*) ou lignes du journal (changelog.*)

Dans un texte :
- {cmd:sq.channel} : la commande entière, dans la langue du texte (« /toadette sq salon »)
- {name:sq.channel} : seulement son dernier mot (« salon ») ; {opt:channel} : une option
- {@page.war} : le texte d'une autre clé
- {sub}, {heure} et {manquants} restent tels quels : ils servent dans les messages des serveurs
"""
import json
import logging
import re
from functools import cache
from pathlib import Path
from typing import Any

import discord
from babel import Locale, UnknownLocaleError
from discord import app_commands

LOCALES_DIR = Path(__file__).parent / "locales"
REFERENCE = "en"  # Langue de secours, qui a toutes les clés
# Variables des messages écrits par les serveurs : remplacées à l'envoi, pas ici
LITERALS = {"sub", "heure", "manquants"}
TOKEN = re.compile(r"\{(cmd:|name:|opt:|@)?([\w.\-]+)\}")

log = logging.getLogger(__name__)
Texts = dict[str, Any]
_warned: set[tuple[str, str]] = set()


def load_locales(folder: Path = LOCALES_DIR) -> dict[str, Texts]:
    """Tous les fichiers de langue. Un fichier illisible est ignoré (sauf l'anglais)."""
    found: dict[str, Texts] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            texts = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(texts, dict):
                raise ValueError("un objet JSON est attendu")
        except (OSError, ValueError) as e:
            if path.stem == REFERENCE:
                raise
            log.error("Langue ignorée, fichier illisible (%s) : %s", path.name, e)
            continue
        found[path.stem] = texts
    if REFERENCE not in found:
        raise RuntimeError(f"Fichier de langue manquant : {folder / REFERENCE}.json")
    return found


LOCALES = load_locales()


def warn(lang: str, key: str, problem: str) -> None:
    """Avertissement dans les logs, une seule fois par langue et par clé."""
    if (lang, key) not in _warned:
        _warned.add((lang, key))
        log.warning("Traduction %s, clé « %s » : %s", lang, key, problem)


# --- Langues --------------------------------------------------------------------

def languages() -> list[str]:
    """Codes des langues disponibles."""
    return list(LOCALES)


def resolve(code: object) -> str:
    """Langue disponible la plus proche : exacte, sinon une variante (es-419 -> es-ES), sinon anglais."""
    wanted = str(code or "")
    if wanted in LOCALES:
        return wanted
    base = wanted.split("-")[0]
    if base in LOCALES:
        return base
    return next((lang for lang in LOCALES if lang.split("-")[0] == base), REFERENCE)


@cache
def babel_locale(lang: str) -> Locale:
    """Règles CLDR de la langue (pluriels, noms des langues)."""
    try:
        return Locale.parse(lang, sep="-")
    except (UnknownLocaleError, ValueError):
        return Locale.parse(REFERENCE)


def language_name(lang: str) -> str:
    """Nom de la langue dans cette langue : « 日本語 »."""
    return LOCALES[lang].get("language.name") or babel_locale(lang).get_display_name() or lang


def language_label(lang: str, reader: str) -> str:
    """Nom de la langue, suivi de sa traduction pour la personne : « 日本語 (japonais) » (pour la recherche)."""
    own = language_name(lang)
    translated = babel_locale(lang).get_display_name(babel_locale(reader)) or own
    return own if translated.casefold().startswith(own.casefold()) else f"{own} ({translated})"


# --- Textes ---------------------------------------------------------------------

def _lookup(lang: str, key: str) -> tuple[str, Any]:
    """Valeur de la clé, et langue où elle a été trouvée (l'anglais si elle manque)."""
    if key in LOCALES[lang]:
        return lang, LOCALES[lang][key]
    if key in LOCALES[REFERENCE]:
        warn(lang, key, "absente, texte anglais utilisé")
        return REFERENCE, LOCALES[REFERENCE][key]
    warn(lang, key, "inconnue")
    return lang, key


def _text(lang: str, key: str, values: dict[str, Any]) -> str:
    found, value = _lookup(lang, key)
    if isinstance(value, dict):
        form = babel_locale(found).plural_form(abs(int(values.get("count", 0))))
        value = value.get(form) or value.get("other") or key
    return expand(found, key, str(value), values)


def expand(lang: str, key: str, text: str, values: dict[str, Any]) -> str:
    """Remplace les variables et les références du texte (une seule passe : une valeur n'est jamais relue)."""
    def replace(match: re.Match[str]) -> str:
        kind, name = match.groups()
        if kind == "cmd:":
            return command_path(lang, name)
        if kind == "name:":
            return command_name(lang, name)
        if kind == "opt:":
            return _text(lang, f"opt.{name}", {})
        if kind == "@":
            return _text(lang, name, values)
        if name in values:
            return str(values[name])
        if name not in LITERALS:
            warn(lang, key, f"variable « {name} » sans valeur")
        return match.group(0)
    return TOKEN.sub(replace, text)


def t(lang: str, key: str, **values: Any) -> str:
    """Texte de la clé dans la langue, avec ses variables. Le pluriel suit la variable count."""
    return _text(resolve(lang), key, values)


def lines(lang: str, key: str) -> list[str]:
    """Texte en plusieurs lignes (journal des nouveautés)."""
    found, value = _lookup(resolve(lang), key)
    return [expand(found, key, line, {}) for line in value] if isinstance(value, list) else []


def words(lang: str, key: str) -> list[str]:
    """Mots acceptés à la saisie : ceux de la langue d'abord, puis ceux de toutes les autres."""
    order = dict.fromkeys([resolve(lang), REFERENCE, *LOCALES])
    return list(dict.fromkeys(w.lower() for code in order for w in LOCALES[code].get(key, [])))


def word_map(lang: str, meanings: dict[str, Any]) -> dict[str, Any]:
    """Mot -> sens, à partir de {clé: sens}. Si un mot a deux sens selon la langue, celui de lang l'emporte."""
    found: dict[str, Any] = {}
    for code in dict.fromkeys([resolve(lang), REFERENCE, *LOCALES]):
        for key, meaning in meanings.items():
            for word in LOCALES[code].get(key, []):
                found.setdefault(word.lower(), meaning)
    return found


# --- Commandes --------------------------------------------------------------------

def command_key(path: str) -> str:
    """Clé d'une commande : "sq.channel" -> "cmd.sq.channel", ou "cmd.common.…" si war et sq la partagent."""
    key = f"cmd.{path}"
    if f"{key}.name" not in LOCALES[REFERENCE] and path.count(".") == 1:
        key = f"cmd.common.{path.split('.')[1]}"
    return key


def command_name(lang: str, path: str) -> str:
    """Nom d'une commande ou d'un groupe, sans le chemin : "salon"."""
    return _text(lang, f"{command_key(path)}.name", {})


def command_path(lang: str, path: str) -> str:
    """Commande entière : "/toadette sq salon"."""
    parents = [command_name(lang, path.split(".")[0])] if "." in path else []
    return " ".join(["/toadette", *parents, command_name(lang, path)])


def L(key: str) -> app_commands.locale_str:  # pylint: disable=invalid-name
    """Texte de commande : anglais par défaut, et traduit par Discord dans la langue de chacun."""
    return app_commands.locale_str(t(REFERENCE, key), key=key)


class CommandTranslator(app_commands.Translator):
    """Donne à Discord les noms et descriptions des commandes dans chaque langue."""

    async def translate(
        self,
        string: app_commands.locale_str,
        locale: discord.Locale,
        context: app_commands.TranslationContextTypes,
    ) -> str | None:
        """Texte dans cette langue (None : Discord garde l'anglais)."""
        key, lang = string.extras.get("key"), resolve(locale.value)
        return None if key is None or lang == REFERENCE else t(lang, key)
