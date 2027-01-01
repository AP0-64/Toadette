"""Fichiers de langue : mêmes clés, mêmes variables, limites de Discord, aucun texte en dur.

Une nouvelle langue est testée automatiquement dès que son fichier est dans bot/locales.
"""
import ast
import re
import unittest
from pathlib import Path

import discord

from bot import i18n
from bot.changelog import CHANGELOG
from bot.help import PARTS, SUBPAGES, TOPICS, help_page
from bot.i18n import LITERALS, LOCALES, REFERENCE, TOKEN, t
from bot.panel import PAGES
from bot.updates import update_message

ROOT = Path(__file__).parent.parent
EN = LOCALES[REFERENCE]
OTHERS = [lang for lang in LOCALES if lang != REFERENCE]
# Longueurs maximales de Discord, selon la fin de la clé
LIMITS = [
    (r"form\..*title|drop\.form\.title", 45),
    (r"form\..*label|drop\.form\.label", 45),
    (r".*hint|.*summary", 100),
    (r".*form\..*placeholder", 100),
    (r"menu\..*|help\.menu\..*", 150),
    (r"button\..*|.*\.button|poll\.copy(_all)?", 80),
    (r"page\..*|help\.setup|suggest\..*", 80),
    (r"help\..*\.name|help\.commands", 256),
]
PANEL_HINT = re.compile(r"panel\..*")  # Affichées dans un texte, pas dans un formulaire


def texts_of(value) -> list[str]:
    """Tous les textes d'une valeur (texte, pluriels ou liste)."""
    if isinstance(value, dict):
        return list(value.values())
    return value if isinstance(value, list) else [value]


def tokens(value) -> set[str]:
    """Variables et références d'une valeur."""
    return {f"{kind or ''}{name}" for text in texts_of(value) for kind, name in TOKEN.findall(text)}


class SameContent(unittest.TestCase):
    """Toutes les langues disent la même chose."""

    def test_same_keys(self) -> None:
        for lang in OTHERS:
            with self.subTest(lang):
                self.assertEqual(set(EN) - set(LOCALES[lang]), set(), "clés manquantes")
                self.assertEqual(set(LOCALES[lang]) - set(EN), set(), "clés en trop")

    def test_same_types_and_not_empty(self) -> None:
        for lang, texts in LOCALES.items():
            for key, value in texts.items():
                with self.subTest(lang=lang, key=key):
                    self.assertIs(type(value), type(EN[key]))
                    if not key.startswith("input."):
                        self.assertTrue(value and all(text.strip() for text in texts_of(value)))

    def test_same_variables(self) -> None:
        for lang in OTHERS:
            for key, value in LOCALES[lang].items():
                with self.subTest(lang=lang, key=key):
                    # Les références ({cmd:…}, {@…}) comptent aussi : un exemple oublié se voit
                    self.assertEqual(tokens(value), tokens(EN[key]))

    def test_changelog_has_as_many_lines(self) -> None:
        for lang in OTHERS:
            for entry in CHANGELOG:
                self.assertEqual(len(LOCALES[lang][f"changelog.{entry}"]), len(EN[f"changelog.{entry}"]))

    def test_plural_forms(self) -> None:
        """Chaque langue a les formes qu'elle utilise pour les nombres courants."""
        for lang, texts in LOCALES.items():
            needed = {i18n.babel_locale(lang).plural_form(n) for n in range(1000)} | {"other"}
            for key, value in texts.items():
                if isinstance(value, dict):
                    with self.subTest(lang=lang, key=key):
                        self.assertEqual(needed - set(value), set())

    def test_languages_known_by_discord(self) -> None:
        """Le nom du fichier est un code de langue de Discord (ou sa base : en pour en-US et en-GB)."""
        codes = {locale.value for locale in discord.Locale}
        for lang in LOCALES:
            self.assertTrue(lang in codes or any(c.split("-")[0] == lang for c in codes), lang)

    def test_no_duplicate_key(self) -> None:
        """json garde la dernière en silence."""
        for path in i18n.LOCALES_DIR.glob("*.json"):
            keys = re.findall(r'^  "([^"]+)":', path.read_text(encoding="utf-8"), re.MULTILINE)
            self.assertEqual(len(keys), len(set(keys)), path.name)
            self.assertEqual(set(keys), set(LOCALES[path.stem]), path.name)


class Limits(unittest.TestCase):
    """Rien n'est refusé ni coupé par Discord."""

    def test_short_texts(self) -> None:
        for lang, texts in LOCALES.items():
            for key in texts:
                if PANEL_HINT.fullmatch(key) or isinstance(texts[key], list):
                    continue
                limit = next((size for pattern, size in LIMITS if re.fullmatch(pattern, key)), None)
                if limit:
                    with self.subTest(lang=lang, key=key):
                        self.assertLessEqual(len(t(lang, key)), limit)

    def test_help_pages(self) -> None:
        for lang in LOCALES:
            for topic in [key for key, *_ in TOPICS] + list(SUBPAGES):
                with self.subTest(lang=lang, topic=topic):
                    embed = help_page(topic, lang)
                    self.assertLessEqual(len(embed), 6000)
                    self.assertLessEqual(len(embed.title or ""), 256)
                    keys = (
                        [f"help.home.{key}" for key, *_ in TOPICS[1:]] if topic == "home"
                        else [f"help.{topic}.{part}" for part in PARTS[topic]]
                        + ([f"help.{topic}.commands"] if topic != "setup" else [])
                    )
                    self.assertEqual(len(keys), len(embed.fields))
                    for key in keys:
                        self.assertLessEqual(len(t(lang, key)), 1024, key)

    def test_messages(self) -> None:
        for lang in LOCALES:
            with self.subTest(lang):
                name = "x" * 100  # Nom de serveur le plus long
                self.assertLessEqual(len(t(lang, "welcome", guild=name, language="x" * 30)), 2000)
                for start in range(len(CHANGELOG)):
                    self.assertLessEqual(len(update_message(lang, CHANGELOG[start:start + 3])), 2000)


# --- Textes en dur ----------------------------------------------------------------

# Textes du code jamais montrés aux utilisateurs, ou pas à traduire
ALLOWED = {
    "toadette",  # Nom de la commande principale
    "MK8DX 150cc Lounge #sq-schedule",  # Nom propre (auteur du planning)
    "Oubliez pas de voter",  # Anciens messages par défaut, reconnus par la migration
    "Oubliez pas de mettre vos dispos",
    "{sub} il manque quelqu'un pour la war de {heure}, viens en vocal !",
    "✅ Toadette est en ligne.",
    "💤 Toadette se désactive.",
}
NOT_SHOWN = {"print", "error", "warning", "info", "warn", "RuntimeError", "ValueError", "execute", "executemany",
             "compile", "fullmatch", "search", "findall", "sub", "split", "strftime"}
WORDS = re.compile(r"[^\W\d_]{2,}\s+[^\W\d_]{2,}")
VISIBLE = {"label", "title", "description", "placeholder", "content", "text", "reason", "name"}


class HardcodedText(ast.NodeVisitor):
    """Repère les textes écrits dans le code, sauf docstrings, logs, SQL et expressions régulières."""

    def __init__(self) -> None:
        self.found: list[tuple[int, str]] = []

    def visit_Expr(self, node: ast.Expr) -> None:  # pylint: disable=invalid-name
        """Docstring : ignorée."""
        if not isinstance(node.value, ast.Constant):
            self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:  # pylint: disable=invalid-name
        """Logs, SQL, expressions régulières : ignorés. Paramètres visibles : tout mot est suspect."""
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name in NOT_SHOWN:
            return
        for keyword in node.keywords:
            if keyword.arg in VISIBLE:
                for part in ast.walk(keyword.value):
                    if self.outside_call(keyword.value, part) and part.value not in ALLOWED:
                        if re.search(r"[^\W\d_]{2,}", part.value):
                            self.found.append((part.lineno, part.value))
        self.generic_visit(node)

    @staticmethod
    def outside_call(root: ast.AST, part: ast.AST) -> bool:
        """Constante texte directe du paramètre (pas une clé donnée à t())."""
        nested = {id(n) for call in ast.walk(root) if isinstance(call, ast.Call) for n in ast.walk(call)}
        return isinstance(part, ast.Constant) and isinstance(part.value, str) and id(part) not in nested

    def visit_Constant(self, node: ast.Constant) -> None:  # pylint: disable=invalid-name
        """Une phrase, ou un mot accentué."""
        if isinstance(node.value, str) and node.value not in ALLOWED:
            if WORDS.search(node.value) or re.search(r"[À-ÖØ-öø-ÿ\u3040-\u30ff\u4e00-\u9fff]", node.value):
                self.found.append((node.lineno, node.value))


def used_keys() -> tuple[set[str], list[str]]:
    """Clés de traduction du code : exactes, et modèles pour celles qui sont calculées (f"page.{page}")."""
    exact, patterns = set(), []
    for path in (ROOT / "bot").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                exact.add(node.value)
            elif isinstance(node, ast.JoinedStr):
                pattern = "".join(
                    re.escape(part.value) if isinstance(part, ast.Constant) else r"[\w.\-]+" for part in node.values
                )
                if re.match(r"[a-z_]+\\\.", pattern):
                    patterns.append(pattern)
    return exact, patterns


class Code(unittest.TestCase):
    """Le code n'affiche que des textes des fichiers de langue."""

    def test_no_hardcoded_text(self) -> None:
        for path in sorted((ROOT / "bot").glob("*.py")):
            visitor = HardcodedText()
            visitor.visit(ast.parse(path.read_text(encoding="utf-8")))
            # Le SQL des tables, partagé avec execute() par des variables
            found = [(line, text) for line, text in visitor.found if not re.match(r"(SELECT|INSERT|DELETE|CREATE) ", text)]
            with self.subTest(path.name):
                self.assertEqual(found, [])

    def test_keys_exist(self) -> None:
        """Toute clé écrite en entier dans le code existe en anglais."""
        families = {key.split(".")[0] for key in EN}
        exact, _ = used_keys()
        keys = {k for k in exact if re.fullmatch(r"[a-z]+(\.[\w\-]+)+", k) and k.split(".")[0] in families}
        commands = {k for k in keys if f"cmd.{k}.name" in EN}  # command(group, "sq.channel")
        self.assertEqual(keys - commands - set(EN), set())

    def test_no_unused_key(self) -> None:
        exact, patterns = used_keys()
        refs = {name for texts in EN.values() for text in texts_of(texts) for _, name in TOKEN.findall(text)}
        unused = {
            key for key in EN
            if key not in exact and key not in refs and not any(re.fullmatch(p, key) for p in patterns)
        }
        self.assertEqual(unused, set())

    def test_every_page_has_a_name(self) -> None:
        self.assertEqual({f"page.{page}" for page in PAGES} - set(EN), set())

    def test_references(self) -> None:
        """{cmd:…}, {opt:…} et {@…} désignent des clés qui existent."""
        for key, value in EN.items():
            for token in tokens(value):
                kind, _, name = token.rpartition(":")
                if token.startswith("@"):
                    self.assertIn(token[1:], EN, key)
                elif kind == "opt":
                    self.assertIn(f"opt.{name}", EN, key)
                elif kind:
                    self.assertIn(f"{i18n.command_key(name)}.name", EN, key)
        self.assertTrue(LITERALS)


if __name__ == "__main__":
    unittest.main()
