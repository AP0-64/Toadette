"""SQ : planning mémorisé, sondages du jour, lobbies, rappels et vidage du salon.

Chaque jour, comme pour les wars : le salon est vidé à clean_time, puis les sondages
des SQ des 24h suivantes sont postés à polls_time. Le vidage supprime aussi le message
du planning : ses events sont donc gardés dans la base (table sq_planning).
"""
import datetime
import json
import time
from dataclasses import asdict

import discord

from .client import resolve_channel
from .config import CAN_EMOJI, SQ_COLOR
from .lobby import delete_lobby, open_lobby
from .polls import empty_channel, hydrate_votes, refresh_buttons, send_poll
from .settings import GuildSettings, database
from .state import (
    Event,
    channel_lock,
    find_lobbies,
    lobby_timestamp,
    planning_events,
    read_channel,
)
from .timeutil import at_time, last_time, zone

Polls = dict[str, tuple[discord.Message, Event]]


# --- Planning -----------------------------------------------------------------

def load_planning(settings: GuildSettings) -> tuple[int, list[Event]]:
    """Message (0 si aucun) et events du dernier planning vu dans le salon SQ."""
    row = database().execute(
        "SELECT message_id, events FROM sq_planning WHERE guild_id = ? AND channel_id = ?",
        (settings.guild_id, settings.sq.channel_id),
    ).fetchone()
    return (row[0], [Event(**e) for e in json.loads(row[1])]) if row else (0, [])


def remember_planning(settings: GuildSettings, message: discord.Message | None) -> bool:
    """Garde les events du planning. True s'il est nouveau ou modifié.

    Un planning plus ancien que celui déjà gardé (épinglé, par exemple) est ignoré.
    """
    if message is None:
        return False
    events = planning_events(message, settings.sq.planning_authors)
    known_id, known_events = load_planning(settings)
    if message.id < known_id or (message.id == known_id and events == known_events):
        return False
    db = database()
    db.execute(
        "INSERT OR REPLACE INTO sq_planning (guild_id, channel_id, message_id, events) VALUES (?, ?, ?, ?)",
        (settings.guild_id, settings.sq.channel_id, message.id, json.dumps([asdict(e) for e in events])),
    )
    db.commit()
    return True


def todays_events(settings: GuildSettings, now: datetime.datetime | None = None) -> list[Event]:
    """Events pas encore commencés du cycle en cours (24h à partir de l'heure des sondages).

    Aucun entre le vidage du salon et l'heure des sondages : le salon doit rester vide.
    """
    sq = settings.sq
    tz = zone(settings.timezone)
    now = now or datetime.datetime.now(tz)
    start = last_time(sq.polls_time, tz, now)
    if sq.clean_time is not None and last_time(sq.clean_time, tz, now) > start:
        return []
    end = at_time(start.date() + datetime.timedelta(days=1), sq.polls_time, tz)
    return [
        event for event in load_planning(settings)[1]
        if now.timestamp() < event.timestamp <= end.timestamp()
    ]


# --- Sondages et lobbies ------------------------------------------------------

async def post_missing(channel: discord.TextChannel, settings: GuildSettings, polls: Polls) -> None:
    """Poste les sondages du jour qui manquent. À appeler avec channel_lock(channel.id)."""
    for event in sorted(todays_events(settings), key=lambda e: e.timestamp):
        if event.event_id not in polls:
            title = f"{event.format_type} (ID: #{event.event_id})"
            message = await send_poll(channel, settings.sq, title, event.timestamp, SQ_COLOR)
            polls[event.event_id] = (message, event)


async def process_channel(channel: discord.TextChannel, settings: GuildSettings) -> None:
    """Chaque minute : planning relu, lobbies ouverts et supprimés. Avec channel_lock(channel.id).

    Un planning nouveau ou modifié fait poster tout de suite les sondages du jour qui manquent.
    """
    sq = settings.sq
    now = time.time()
    state = await read_channel(channel, sq.planning_authors)
    if remember_planning(settings, state.planning):
        await post_missing(channel, settings, state.polls)

    # Lobby (réessayé chaque minute tant qu'il n'y a pas assez de 'Can' pour une squad)
    lobbies = await find_lobbies(channel, include_archived=True)
    for event_id, (message, event) in state.polls.items():
        if event_id in lobbies:
            continue
        if event.timestamp - sq.lobby_before * 60 <= now < event.timestamp:
            votes = await hydrate_votes(message)
            await open_lobby(event, channel, list(votes[CAN_EMOJI]), sq)

    for lobby in lobbies.values():
        timestamp = await lobby_timestamp(lobby, sq.lobby_before * 60)
        if timestamp is not None and now >= timestamp + sq.cleanup_after * 60:
            await delete_lobby(lobby)


async def sq_channel(settings: GuildSettings) -> discord.TextChannel | None:
    """Salon SQ du serveur (None si désactivé ou introuvable)."""
    if settings.sq.channel_id is None:
        return None
    channel = await resolve_channel(settings.sq.channel_id)
    return channel if isinstance(channel, discord.TextChannel) else None


async def post_sq_polls(settings: GuildSettings) -> None:
    """Poste les sondages du jour qui manquent, et remet à jour les boutons des autres."""
    channel = await sq_channel(settings)
    if channel is None:
        return
    async with channel_lock(channel.id):
        try:
            state = await read_channel(channel, settings.sq.planning_authors)
            remember_planning(settings, state.planning)
            for message, _ in list(state.polls.values()):
                await refresh_buttons(message, settings)
            await post_missing(channel, settings, state.polls)
        except discord.HTTPException as e:
            print(f"Impossible de poster les sondages SQ ({channel.id}) : {e}")


async def clean_sq(settings: GuildSettings) -> None:
    """Vide le salon SQ (sauf les messages épinglés), après avoir mémorisé le planning."""
    channel = await sq_channel(settings)
    if channel is None:
        return
    async with channel_lock(channel.id):
        try:
            state = await read_channel(channel, settings.sq.planning_authors)
        except discord.HTTPException as e:
            # Sans avoir relu le planning, le supprimer le perdrait peut-être
            print(f"Salon SQ non vidé, lecture impossible ({channel.id}) : {e}")
            return
        remember_planning(settings, state.planning)
        await empty_channel(channel)
