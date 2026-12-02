"""Boucles de fond : SQ (sondages, lobbies, pings) et messages programmés de chaque serveur."""
import datetime
import time
import traceback

import discord
from discord.ext import tasks

from .lineup import check_lineups, forget_old_checks
from .lobby import delete_lobby, open_lobby
from .polls import create_poll, delete_poll, resolve_channel
from .settings import GuildSettings, all_settings
from .state import (
    channel_lock,
    find_lobbies,
    lobby_timestamp,
    planning_events,
    read_channel,
)
from .text import send_text
from .timeutil import is_due, zone
from .war import post_war_polls, purge_channels, send_missing


# --- SQ -----------------------------------------------------------------------

@tasks.loop(minutes=1)
async def check_channels() -> None:
    """Chaque minute, dans chaque salon SQ : sondages, lobbies, suppressions."""
    for settings in all_settings():
        channel_id = settings.sq.channel_id
        if channel_id is None:
            continue
        channel = await resolve_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            continue
        async with channel_lock(channel_id):
            try:
                await process_channel(channel, settings)
            except discord.HTTPException as e:
                print(f"Erreur HTTP sur le salon {channel_id} : {e}")


async def process_channel(channel: discord.TextChannel, settings: GuildSettings) -> None:
    """Relit le salon SQ et fait ce qui est dû. À appeler avec channel_lock(channel.id).

    Sondage poll_before avant l'event, lobby lobby_before avant, puis lobby et
    sondage supprimés cleanup_after après le début. Un ping sans plus aucun
    sondage au-dessus de lui est supprimé.
    """
    sq = settings.sq
    now = time.time()
    state = await read_channel(channel, sq.planning_authors, sq.clear_on_planning)
    planning, polls = state.planning, state.polls

    # Sondage de chaque event du planning qui n'en a pas encore
    if planning is not None:
        for event in planning_events(planning, sq.planning_authors):
            if event.event_id in polls:
                continue
            if event.timestamp - sq.poll_before * 60 <= now < event.timestamp:
                message = await create_poll(channel, event)
                polls[event.event_id] = (message, event)

    # Lobby (réessayé chaque minute tant que personne n'a voté 'Can')
    lobbies = await find_lobbies(channel, include_archived=True)
    for event_id, (message, event) in polls.items():
        if event_id in lobbies:
            continue
        if event.timestamp - sq.lobby_before * 60 <= now < event.timestamp:
            await open_lobby(event, message, sq)

    # Suppression du lobby
    for lobby in lobbies.values():
        timestamp = await lobby_timestamp(lobby, sq.lobby_before * 60)
        if timestamp is not None and now >= timestamp + sq.cleanup_after * 60:
            await delete_lobby(lobby)

    # Suppression du sondage, devenu inutile
    remaining = []
    for message, event in polls.values():
        if now >= event.timestamp + sq.cleanup_after * 60:
            await delete_poll(message)
        else:
            remaining.append(message)

    # Ping : supprimé dès qu'aucun sondage n'est au-dessus de lui (si activé)
    if not sq.delete_pings:
        return
    for ping in state.pings:
        if not any(poll.created_at < ping.created_at for poll in remaining):
            await delete_ping(ping)


async def delete_ping(message: discord.Message) -> None:
    """Supprime un ping devenu inutile."""
    try:
        await message.delete()
    except discord.NotFound:
        pass  # Déjà supprimé à la main
    except discord.HTTPException as e:
        print(f"Impossible de supprimer le ping {message.id} : {e}")


# --- Messages programmés ------------------------------------------------------

_last_tick: datetime.datetime | None = None


@tasks.loop(seconds=20)
async def scheduled_tasks() -> None:
    """Lance ce qui est programmé entre le passage précédent et maintenant.

    Les heures sont celles du fuseau de chaque serveur. Ce qui tombait pendant
    que le bot était éteint n'est pas rattrapé (sauf les sondages de war, au démarrage).
    """
    global _last_tick  # pylint: disable=global-statement
    now = datetime.datetime.now(datetime.timezone.utc)
    last, _last_tick = _last_tick, now
    if last is None:
        return
    for settings in all_settings():
        try:
            await run_due(settings, last, now)
        except Exception:  # pylint: disable=broad-exception-caught
            # Un serveur mal réglé ne doit pas arrêter la boucle des autres
            print(f"Erreur dans les tâches du serveur {settings.guild_id} :")
            traceback.print_exc()


async def run_due(
    settings: GuildSettings, last: datetime.datetime, now: datetime.datetime
) -> None:
    """Nettoyage, puis sondages de war, rappels, joueurs manquants et pings SQ dus."""
    tz = zone(settings.timezone)

    def due(hhmm: str | None) -> bool:
        return hhmm is not None and is_due(hhmm, tz, last, now)

    if settings.purge.channel_ids and due(settings.purge.time):
        await purge_channels(settings)

    war = settings.war
    if war.channel_id is not None:
        if due(war.polls_time):
            await post_war_polls(settings)
        for reminder in war.reminders:
            if due(reminder.time):
                await send_text(war.channel_id, reminder.text)
        if due(war.missing_time):
            await send_missing(settings)

    sq = settings.sq
    if sq.channel_id is not None:
        for ping in sq.pings:
            if due(ping.time):
                await send_text(sq.channel_id, ping.text)


# --- Line-up de war -----------------------------------------------------------

@tasks.loop(seconds=30)
async def lineup_checks() -> None:
    """Toutes les 30 s : vocal vérifié et subs pingés pour les wars dont c'est l'heure."""
    forget_old_checks()
    for settings in all_settings():
        try:
            await check_lineups(settings)
        except Exception:  # pylint: disable=broad-exception-caught
            print(f"Erreur dans la line-up du serveur {settings.guild_id} :")
            traceback.print_exc()


def start_loops() -> None:
    """Démarre les boucles de fond (une seule fois)."""
    for loop in (check_channels, scheduled_tasks, lineup_checks):
        if not loop.is_running():
            loop.start()
