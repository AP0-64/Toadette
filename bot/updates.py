"""Annonce des mises à jour du bot dans le salon choisi par chaque serveur.

Le bot calcule une empreinte de son code (fichiers bot/*.py) : elle change dès que le
code est modifié. Chaque serveur garde la dernière empreinte qu'on lui a annoncée.

- Au démarrage : chaque serveur qui a un salon et dont l'empreinte est dépassée reçoit
  « Toadette a été mis à jour », avec les nouveautés du journal (changelog.py) qu'il
  n'a pas encore reçues.
- Quand un serveur choisit son salon pour la première fois : il reçoit tout de suite
  les nouveautés de la dernière version (ça montre aussi que le salon marche).

Comme les messages d'allumage, rien n'est envoyé sans TOADETTE_STATUS_MESSAGES=1
(lancement en local).
"""
import hashlib
from functools import cache
from pathlib import Path

import discord

from .changelog import CHANGELOG
from .client import text_channel
from .config import status_messages_enabled
from .i18n import lines, t
from .settings import GuildSettings, all_settings, save_settings
from .text import guild_language

CODE_DIR = Path(__file__).parent


@cache
def code_fingerprint() -> str:
    """Empreinte du code du bot : change dès qu'un fichier .py est modifié, ajouté ou retiré."""
    digest = hashlib.sha256()
    for path in sorted(CODE_DIR.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def new_entries(last_announced: str | None) -> list[str]:
    """Entrées du journal plus récentes que la dernière annoncée (3 au plus).

    Si le serveur n'a encore rien reçu, seule la dernière entrée est envoyée.
    """
    if last_announced is None:
        return CHANGELOG[:1]
    entries = []
    for entry in CHANGELOG:
        if entry == last_announced:
            break
        entries.append(entry)
    return entries[:3]


def update_message(language: str, entries: list[str]) -> str:
    """Texte de l'annonce, dans la langue du serveur."""
    notes = [line for entry in entries for line in lines(language, f"changelog.{entry}")]
    if not notes:
        notes = [t(language, "update.generic")]
    return "\n".join([
        t(language, "update.title"), *(f"• {note}" for note in notes), t(language, "update.footer"),
    ])


async def announce_to(settings: GuildSettings) -> None:
    """Annonce la mise à jour au serveur s'il a un salon et qu'il ne l'a pas encore reçue."""
    updates = settings.updates
    fingerprint = code_fingerprint()
    if not status_messages_enabled() or updates.seen == fingerprint:
        return
    channel = await text_channel(updates.channel_id)
    if channel is None:
        return
    try:
        await channel.send(
            update_message(guild_language(settings), new_entries(updates.seen_changelog))[:2000],
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException as e:
        print(f"Impossible d'annoncer la mise à jour ({updates.channel_id}) : {e}")
        return  # Réessayé au prochain démarrage ou changement de salon
    updates.seen = fingerprint
    updates.seen_changelog = CHANGELOG[0] if CHANGELOG else None
    save_settings(settings)


async def announce_update() -> None:
    """Au démarrage : annonce la mise à jour aux serveurs qui ne l'ont pas encore reçue."""
    for settings in all_settings():
        await announce_to(settings)
