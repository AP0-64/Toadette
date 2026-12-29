"""Lobby : fil privé ouvert à H-1 pour les joueurs 'Can'."""
import re
from datetime import datetime

import discord

from .i18n import t
from .settings import SQSettings
from .state import Event, channel_lock, find_lobbies
from .timeutil import format_duration


def thread_name(event: Event, suffix: str) -> str:
    """Nom du fil : date - format - #id - suffixe (100 caractères max)."""
    dt = datetime.fromtimestamp(event.timestamp)
    date_str = f"{dt.month}/{dt.day}, {dt:%H:%M:%S}"
    return f"{date_str} - {event.format_type} - #{event.event_id} - {suffix}"[:100]


def squad_size(event: Event) -> int | None:
    """Joueurs par squad : "3v3" -> 3 (None si le format n'en donne pas, ex. FFA)."""
    match = re.search(r"(\d+)\s*v\s*\d+", event.format_type, re.IGNORECASE)
    return int(match.group(1)) if match else None


def lobby_text(event: Event, can_ids: list[int], sq: SQSettings, language: str) -> str:
    """Message d'accueil du lobby, dans la langue du serveur."""
    ts = event.timestamp
    size = squad_size(event)
    # L'heure relative doit rester le premier <t:…:R> du message : state.py y relit l'heure de l'event
    intro = t(
        language, "lobby.intro",
        event=f"**{event.format_type} (ID: #{event.event_id})**", when=f"<t:{ts}:R>", time=f"<t:{ts}:t>",
    )
    if not sq.registration_url:
        squads = t(language, "lobby.talk")
    elif size:
        squads = t(language, "lobby.register_size", size=size, url=sq.registration_url)
    else:
        squads = t(language, "lobby.register", url=sq.registration_url)
    deleted = t(
        language, "lobby.deleted_at",
        time=f"<t:{ts + sq.cleanup_after * 60}:t>", after=format_duration(sq.cleanup_after, language),
    )
    mentions = " ".join(f"<@{uid}>" for uid in can_ids)
    return f"{mentions}\n{intro}\n\n{squads}\n{deleted}"


async def open_lobby(
    event: Event, channel: discord.TextChannel, can_ids: list[int], sq: SQSettings, language: str
) -> bool:
    """H-1 : crée un fil privé avec tous les 'Can'. Retourne True si le lobby est créé.

    Rien (ni fil, ni ping) tant qu'il n'y a pas assez de 'Can' pour former une squad.
    """
    if len(can_ids) < (squad_size(event) or 1):
        return False

    try:
        lobby = await channel.create_thread(
            name=thread_name(event, "Lobby"),
            type=discord.ChannelType.private_thread,
            invitable=False,
            auto_archive_duration=1440,
            reason=t(language, "lobby.audit_reason", id=event.event_id),
        )
    except (discord.Forbidden, discord.HTTPException) as e:
        print(f"Impossible de créer le lobby : {e}")
        return False

    for uid in can_ids:
        try:
            await lobby.add_user(discord.Object(id=uid))
        except discord.HTTPException:
            pass

    await lobby.send(lobby_text(event, can_ids, sq, language)[:2000])
    return True


async def sync_lobby(
    message: discord.Message, event: Event, user_id: int, is_can: bool, language: str
) -> None:
    """Répercute un changement de vote 'Can' sur le lobby déjà ouvert."""
    channel = message.channel
    if not isinstance(channel, discord.TextChannel):
        return
    async with channel_lock(channel.id):
        lobby = (await find_lobbies(channel)).get(event.event_id)
        if lobby is None:
            return
        try:
            if is_can:
                await lobby.add_user(discord.Object(id=user_id))
                await lobby.send(t(language, "lobby.joined", user=f"<@{user_id}>"))
            else:
                await lobby.remove_user(discord.Object(id=user_id))
        except discord.HTTPException:
            pass


async def delete_lobby(lobby: discord.Thread) -> None:
    """Supprime le lobby d'un event terminé."""
    try:
        await lobby.delete()
    except discord.NotFound:
        pass  # Déjà supprimé à la main
    except discord.HTTPException as e:
        print(f"Impossible de supprimer le fil {lobby.id} : {e}")
