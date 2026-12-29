"""Wars : sondages quotidiens, joueurs manquants et nettoyage des salons.

Salons, heures, messages et durées viennent des réglages du serveur (settings.py).
Les sondages sont retrouvés dans les salons. Votes, drops et boutons : polls.py.
"""
import datetime
import time

import discord

from .client import text_channel
from .config import CAN_EMOJI, WAR_COLOR
from .i18n import t
from .polls import empty_channel, get_votes, refresh_buttons, send_poll, war_timestamp
from .settings import GuildSettings
from .state import channel_lock
from .text import guild_language, send_text
from .timeutil import at_time, last_time, zone


# --- Sondages -----------------------------------------------------------------

def poll_title(settings: GuildSettings, timestamp: int) -> str:
    """ "War 20" (ou "War 20:30"), à l'heure du serveur."""
    when = datetime.datetime.fromtimestamp(timestamp, zone(settings.timezone))
    hour = f"{when.hour}" if when.minute == 0 else f"{when.hour}:{when.minute:02d}"
    return f"{settings.war.title} {hour}"


async def find_war_polls(channel: discord.TextChannel) -> dict[int, discord.Message]:
    """Sondages de war présents dans le salon, par heure de la war."""
    polls: dict[int, discord.Message] = {}
    async for message in channel.history(limit=100):
        timestamp = war_timestamp(message)
        if timestamp is not None:
            polls.setdefault(timestamp, message)
    return polls


def current_wars(settings: GuildSettings) -> list[int]:
    """Timestamps des wars du cycle en cours.

    Un cycle commence à l'heure des sondages (ex. 23h35) et couvre les 24h
    suivantes : ce sont les wars dont les sondages ont été postés à cette heure.
    """
    tz = zone(settings.timezone)
    polls_at = last_time(settings.war.polls_time, tz, datetime.datetime.now(tz))
    stamps = []
    for hhmm in settings.war.hours:
        war = at_time(polls_at.date(), hhmm, tz)
        if war <= polls_at:
            war = at_time(polls_at.date() + datetime.timedelta(days=1), hhmm, tz)
        stamps.append(int(war.timestamp()))
    return sorted(stamps)


async def post_war_polls(settings: GuildSettings) -> None:
    """Poste les sondages du cycle qui manquent, et remet à jour les boutons des autres."""
    channel = await text_channel(settings.war.channel_id)
    if channel is None:
        return
    now = time.time()
    async with channel_lock(channel.id):
        try:
            existing = await find_war_polls(channel)
            for timestamp in current_wars(settings):
                if timestamp > now and timestamp not in existing:
                    await send_poll(
                        channel, settings.war, poll_title(settings, timestamp), timestamp, WAR_COLOR,
                        guild_language(settings),
                    )
            for message in existing.values():
                await refresh_buttons(message, settings)
        except discord.HTTPException as e:
            print(f"Impossible de poster ou de mettre à jour les sondages de war ({channel.id}) : {e}")


# --- Joueurs manquants et nettoyage -------------------------------------------

async def missing_lines(settings: GuildSettings) -> list[str]:
    """Lignes « 21:00 : +x » des wars du cycle à qui il manque 1 à max_missing joueurs."""
    war = settings.war
    channel = await text_channel(war.channel_id)
    if channel is None:
        return []
    lines, lang = [], guild_language(settings)
    async with channel_lock(channel.id):
        polls = await find_war_polls(channel)
        for timestamp in current_wars(settings):
            message = polls.get(timestamp)
            if message is None:
                continue
            missing = war.team_size - len(get_votes(message.id)[CAN_EMOJI])
            if 0 < missing <= war.max_missing:
                lines.append(t(lang, "war.missing_line", time=f"<t:{timestamp}:t>", missing=missing))
    return lines


async def send_missing(settings: GuildSettings) -> None:
    """Message des joueurs manquants (rien si aucune war n'est à 1-max_missing près)."""
    war = settings.war
    try:
        lines = await missing_lines(settings)
    except discord.HTTPException as e:
        print(f"Impossible de compter les dispos de war ({war.channel_id}) : {e}")
        return
    if not lines or war.channel_id is None:
        return
    missing = "\n".join(lines)
    if "{manquants}" in war.missing_text:
        text = war.missing_text.replace("{manquants}", missing)
    else:
        text = f"{missing}\n{war.missing_text}"
    await send_text(war.channel_id, text)


async def purge_channels(settings: GuildSettings) -> None:
    """Vide les salons à nettoyer, sauf les messages épinglés."""
    for channel_id in settings.purge.channel_ids:
        channel = await text_channel(channel_id)
        if channel is not None:
            async with channel_lock(channel_id):
                await empty_channel(channel)
