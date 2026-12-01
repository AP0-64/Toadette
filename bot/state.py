"""État du bot relu directement sur Discord : planning, sondages publiés et lobbies.

Rien n'est stocké sur disque : après un redémarrage, le bot retrouve tout en
relisant ses salons.
"""
import asyncio
import re
from dataclasses import dataclass

import discord

from .client import client
from .config import HISTORY_LIMIT, POLL_LINE_PATTERN

POLL_TITLE_PATTERN = re.compile(r"^(.*) \(ID: #(\d+)\)$")
POLL_TIME_PATTERN = re.compile(r"<t:(\d+):F>")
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
        for event_id, format_type, timestamp in POLL_LINE_PATTERN.findall(message.content)
    ]


def poll_event(message: discord.Message) -> Event | None:
    """Event d'un sondage publié par le bot (None si ce n'est pas un sondage)."""
    if message.author != client.user or not message.embeds:
        return None
    embed = message.embeds[0]
    title = POLL_TITLE_PATTERN.match(embed.title or "")
    when = POLL_TIME_PATTERN.search(embed.description or "")
    if not title or not when:
        return None
    return Event(title.group(2), title.group(1), int(when.group(1)))


def is_ping(message: discord.Message) -> bool:
    """Ping programmé : seul message texte du bot dans le salon SQ (les sondages sont des embeds)."""
    return (
        message.author == client.user
        and not message.embeds
        and message.type == discord.MessageType.default
    )


@dataclass
class ChannelState:
    """Ce que le bot retrouve dans un salon depuis le dernier planning."""
    planning: discord.Message | None
    polls: dict[str, tuple[discord.Message, Event]]  # par event_id
    pings: list[discord.Message]  # pings programmés


async def read_channel(
    channel: discord.TextChannel, authors: list[str], cleared: bool = True
) -> ChannelState:
    """Retourne le dernier planning du salon, et les sondages et pings du salon.

    cleared : le salon est vidé à chaque planning, donc ce qui le précède est
    obsolète et la lecture s'arrête au planning. Sinon, les sondages plus anciens
    sont aussi relus, pour être supprimés après leur event.
    """
    planning: discord.Message | None = None
    polls: dict[str, tuple[discord.Message, Event]] = {}
    pings: list[discord.Message] = []
    async for message in channel.history(limit=HISTORY_LIMIT):
        if planning_events(message, authors):
            if cleared:
                return ChannelState(message, polls, pings)
            planning = planning or message
            continue
        event = poll_event(message)
        if event:
            polls.setdefault(event.event_id, (message, event))
        elif is_ping(message):
            pings.append(message)
    return ChannelState(planning, polls, pings)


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
