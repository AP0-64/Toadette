"""Boucles de fond : SQ (planning, lobbies), sondages et messages programmés de chaque serveur."""
import datetime
import traceback

import discord
from discord.ext import tasks

from .client import text_channel
from .lineup import check_lineups, forget_old_checks
from .reminders import send_due_reminders
from .settings import GuildSettings, all_settings
from .sq import clean_sq, post_sq_polls, process_channel, todays_events
from .state import channel_lock
from .text import reminder_text, send_text
from .timeutil import is_due, zone
from .war import post_war_polls, purge_channels, send_missing


# --- SQ -----------------------------------------------------------------------

@tasks.loop(minutes=1)
async def check_channels() -> None:
    """Chaque minute, dans chaque salon SQ : planning relu, lobbies ouverts et supprimés."""
    for settings in all_settings():
        channel = await text_channel(settings.sq.channel_id)
        if channel is None:
            continue
        async with channel_lock(channel.id):
            try:
                await process_channel(channel, settings)
            except discord.HTTPException as e:
                print(f"Erreur HTTP sur le salon {channel.id} : {e}")


# --- Messages programmés ------------------------------------------------------

_last_tick: datetime.datetime | None = None


@tasks.loop(seconds=20)
async def scheduled_tasks() -> None:
    """Lance ce qui est programmé entre le passage précédent et maintenant.

    Les heures sont celles du fuseau de chaque serveur. Ce qui tombait pendant
    que le bot était éteint n'est pas rattrapé (sauf les sondages, au démarrage,
    et les rappels libres de moins d'une heure).
    """
    global _last_tick  # pylint: disable=global-statement
    now = datetime.datetime.now(datetime.timezone.utc)
    last, _last_tick = _last_tick, now
    if last is None:
        return
    for settings in all_settings():
        try:
            await send_due_reminders(settings, now.timestamp())
            await run_due(settings, last, now)
        except Exception:  # pylint: disable=broad-exception-caught
            # Un serveur mal réglé ne doit pas arrêter la boucle des autres
            print(f"Erreur dans les tâches du serveur {settings.guild_id} :")
            traceback.print_exc()


async def run_due(
    settings: GuildSettings, last: datetime.datetime, now: datetime.datetime
) -> None:
    """Nettoyage, puis sondages, rappels et joueurs manquants dus."""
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
                await send_text(war.channel_id, reminder_text(settings, reminder))
        if due(war.missing_time):
            await send_missing(settings)

    sq = settings.sq
    if sq.channel_id is not None:
        if due(sq.clean_time):
            await clean_sq(settings)
        if due(sq.polls_time):
            await post_sq_polls(settings)
        # Un jour sans SQ (ou quand toutes ont commencé), pas de rappel
        if todays_events(settings):
            for ping in sq.pings:
                if due(ping.time):
                    await send_text(sq.channel_id, reminder_text(settings, ping))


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
