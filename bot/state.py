"""État du bot relu directement sur Discord : planning, sondages publiés et lobbies.

Après un redémarrage, le bot retrouve tout en relisant ses salons. Seuls les votes
(polls.py) et le dernier planning (sq.py) sont aussi gardés dans la base.
"""
import asyncio
import re
from dataclasses import dataclass

import discord

from .client import client
from .config import HISTORY_LIMIT

# \3 garantit que les deux timestamps (F et R) sont bien identiques
PLANNING_LINE_PATTERN = re.compile(r"`#(\d+)` \*\*(.*?):\*\* <t:(\d+):F> - <t:\3:R>")
POLL_TITLE_PATTERN = re.compile(r"^(.*) \(ID: #(\d+)\)$")
POLL_TIME_PATTERN = re.compile(r"<t:(\d+):F>")
TITLE_PREFIX = "### "  # Devant le titre d'un sondage
VOTE_CAN_ID = "war:vote:can"  # Bouton présent sous tous les sondages
LOBBY_NAME_PATTERN = re.compile(r" - #(\d+) - Lobby$")
LOBBY_TIME_PATTERN = re.compile(r"<t:(\d+):R>")

# Un verrou par salon : le planning, la boucle et les votes ne se marchent pas dessus
_locks: dict[int, asyncio.Lock] = {}
# Heure de l'event de chaque lobby, lue une seule fois dans son message d'accueil
_lobby_timestamps: dict[int, int] = {}


@dataclass
class Event:
    """Un event du planning."""
    event_id: str
    format_type: str
    timestamp: int


Polls = dict[str, tuple[discord.Message, Event]]  # par event_id


def channel_lock(channel_id: int) -> asyncio.Lock:
    """Verrou propre au salon."""
    return _locks.setdefault(channel_id, asyncio.Lock())


def planning_events(message: discord.Message, authors: list[str]) -> list[Event]:
    """Events d'un message de planning (liste vide si ce n'en est pas un).

    authors : noms d'utilisateur (pas les pseudos) autorisés à poster un planning.
    """
    if message.author.name not in authors:
        return []
    return [
        Event(event_id, format_type, int(timestamp))
        for event_id, format_type, timestamp in PLANNING_LINE_PATTERN.findall(message.content)
    ]


def message_parts(message: discord.Message) -> list[discord.TextDisplay | discord.Button]:
    """Textes et boutons d'un message en composants, dans l'ordre d'affichage."""
    parts: list[discord.TextDisplay | discord.Button] = []

    def walk(component: object) -> None:
        if isinstance(component, (discord.TextDisplay, discord.Button)):
            parts.append(component)
        for child in getattr(component, "children", []):
            walk(child)
        if isinstance(component, discord.SectionComponent):
            walk(component.accessory)

    for component in message.components:
        walk(component)
    return parts


def poll_content(message: discord.Message) -> tuple[str, int] | None:
    """Titre et heure d'un sondage publié par le bot (None si ce n'en est pas un)."""
    if message.author != client.user:
        return None
    if message.embeds:  # Ancien format des sondages : un embed
        embed = message.embeds[0]
        if embed.fields:
            return None  # Message de drop au staff : même titre, mais avec un champ
        title, text = embed.title or "", embed.description or ""
    else:
        parts = message_parts(message)
        if not any(isinstance(p, discord.Button) and p.custom_id == VOTE_CAN_ID for p in parts):
            return None
        header = next((p.content for p in parts if isinstance(p, discord.TextDisplay)), "")
        title, _, text = header.removeprefix(TITLE_PREFIX).partition("\n")
    when = POLL_TIME_PATTERN.search(text)
    return (title, int(when.group(1))) if when else None


def poll_event(message: discord.Message) -> Event | None:
    """Event d'un sondage SQ publié par le bot (None si ce n'en est pas un)."""
    content = poll_content(message)
    title = POLL_TITLE_PATTERN.match(content[0]) if content else None
    if content is None or title is None:
        return None
    return Event(title.group(2), title.group(1), content[1])


@dataclass
class ChannelState:
    """Ce que le bot retrouve dans le salon SQ."""
    planning: discord.Message | None  # Le plus récent
    polls: Polls


async def read_channel(channel: discord.TextChannel, authors: list[str]) -> ChannelState:
    """Retourne le dernier planning et les sondages du salon."""
    planning: discord.Message | None = None
    polls: Polls = {}
    async for message in channel.history(limit=HISTORY_LIMIT):
        event = poll_event(message)
        if event:
            polls.setdefault(event.event_id, (message, event))
        elif planning is None and planning_events(message, authors):
            planning = message
    return ChannelState(planning, polls)


async def find_lobbies(
    channel: discord.TextChannel,
    include_archived: bool = False,
) -> dict[str, discord.Thread]:
    """Retourne les lobbies du salon, par event_id."""
    threads = list(channel.threads)
    if include_archived:
        try:
            async for thread in channel.archived_threads(private=True, limit=50):
                threads.append(thread)
        except discord.HTTPException as e:
            print(f"Impossible de lister les fils archivés : {e}")

    lobbies: dict[str, discord.Thread] = {}
    for thread in threads:
        match = LOBBY_NAME_PATTERN.search(thread.name)
        if match:
            lobbies.setdefault(match.group(1), thread)
    return lobbies


async def lobby_timestamp(thread: discord.Thread, lobby_before: int) -> int | None:
    """Heure de l'event d'un lobby, lue dans le message d'accueil du bot.

    lobby_before : secondes entre l'ouverture du lobby et l'event (si l'accueil est introuvable).
    """
    if thread.id in _lobby_timestamps:
        return _lobby_timestamps[thread.id]

    timestamp = None
    try:
        async for message in thread.history(limit=100, oldest_first=True):
            match = LOBBY_TIME_PATTERN.search(message.content)
            if message.author == client.user and match:
                timestamp = int(match.group(1))
                break
    except discord.HTTPException:
        pass
    # Message d'accueil introuvable : le lobby a normalement été ouvert lobby_before avant
    if timestamp is None and thread.created_at:
        timestamp = int(thread.created_at.timestamp()) + lobby_before
    if timestamp is not None:
        _lobby_timestamps[thread.id] = timestamp
    return timestamp
