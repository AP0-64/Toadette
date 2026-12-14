"""Wars : sondages quotidiens, joueurs manquants et nettoyage des salons.

Salons, heures, messages et durées viennent des réglages du serveur (settings.py).
Les sondages sont retrouvés dans les salons. Votes, drops et boutons : polls.py.
"""
import datetime
import time

import discord

from .client import client, resolve_channel
from .config import CAN_EMOJI, CANT_EMOJI, WAR_COLOR
from .polls import (
    DROPPED_EMOJI,
    VOTE_EMOJIS,
    Poll,
    after_vote,
    apply_vote,
    current_vote,
    empty_channel,
    hydrate_votes,
    is_late,
    refresh_buttons,
    render_poll,
    send_poll,
    war_timestamp,
)
from .settings import GuildSettings
from .state import channel_lock
from .text import send_text
from .timeutil import at_time, last_time, zone


# --- Sondages -----------------------------------------------------------------

def poll_title(settings: GuildSettings, timestamp: int) -> str:
    """ "War 20" (ou "War 20:30"), à l'heure du serveur."""
    when = datetime.datetime.fromtimestamp(timestamp, zone(settings.timezone))
    hour = f"{when.hour}" if when.minute == 0 else f"{when.hour}:{when.minute:02d}"
    return f"{settings.war.title} {hour}"


async def create_war_poll(
    channel: discord.TextChannel, settings: GuildSettings, timestamp: int
) -> None:
    """Poste le sondage d'une war, avec ses boutons de vote."""
    await send_poll(channel, settings.war, poll_title(settings, timestamp), timestamp, WAR_COLOR)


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
    """Poste les sondages du cycle qui manquent (wars pas encore commencées)."""
    channel_id = settings.war.channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    now = time.time()
    async with channel_lock(channel_id):
        try:
            existing = await find_war_polls(channel)
            for timestamp in current_wars(settings):
                if timestamp > now and timestamp not in existing:
                    await create_war_poll(channel, settings, timestamp)
        except discord.HTTPException as e:
            print(f"Impossible de poster les sondages de war ({channel_id}) : {e}")


# --- Votes : anciens sondages à réactions -------------------------------------

async def fetch_war_poll(
    payload: discord.RawReactionActionEvent, settings: GuildSettings
) -> tuple[discord.Message, Poll] | None:
    """Sondage de war visé par une réaction, sinon None."""
    if client.user and payload.user_id == client.user.id:
        return None
    channel = await resolve_channel(payload.channel_id)
    if not isinstance(channel, discord.TextChannel):
        return None
    try:
        message = await channel.fetch_message(payload.message_id)
    except discord.HTTPException:
        return None
    timestamp = war_timestamp(message)
    if timestamp is None:
        return None
    return message, Poll(settings.war, timestamp, None)


async def on_war_reaction_add(
    payload: discord.RawReactionActionEvent, settings: GuildSettings
) -> None:
    """Ancien sondage à réactions : un seul vote par joueur, Dropped sans raison demandée."""
    found = await fetch_war_poll(payload, settings)
    if found is None:
        return
    message, poll = found
    emoji = str(payload.emoji)
    if emoji not in VOTE_EMOJIS:
        return

    async with channel_lock(payload.channel_id):
        votes = await hydrate_votes(message)
        user_id = payload.user_id
        name = payload.member.display_name if payload.member else str(user_id)
        previous = current_vote(votes, user_id)
        for other in VOTE_EMOJIS:
            if other != emoji and (other == previous or (other == CANT_EMOJI and previous == DROPPED_EMOJI)):
                try:
                    await message.remove_reaction(other, discord.Object(id=user_id))
                except discord.HTTPException:
                    pass
        apply_vote(votes, user_id, name, emoji, is_late(poll))
        await render_poll(message, poll, votes)
    await after_vote(poll, message, user_id, name, previous, current_vote(votes, user_id) or emoji)


async def on_war_reaction_remove(
    _payload: discord.RawReactionActionEvent, _settings: GuildSettings
) -> None:
    """Ancien sondage à réactions : retirer sa réaction ne retire pas le vote.

    Un vote se change (en réagissant autrement) mais ne se retire pas. Le bot retire
    lui-même l'ancienne réaction quand on change de vote : ce retrait est ignoré aussi.
    """


async def refresh_copy_buttons(settings: GuildSettings) -> None:
    """Met les boutons à jour sur les sondages déjà postés (Copier ajouté ou retiré, votes)."""
    channel_id = settings.war.channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    async with channel_lock(channel_id):
        try:
            for message in (await find_war_polls(channel)).values():
                await refresh_buttons(message, settings)
        except discord.HTTPException as e:
            print(f"Impossible de mettre à jour les boutons ({channel_id}) : {e}")


# --- Joueurs manquants et nettoyage -------------------------------------------

async def missing_lines(settings: GuildSettings) -> list[str]:
    """Lignes « 21:00 : +x » des wars du cycle à qui il manque 1 à max_missing joueurs."""
    war = settings.war
    if war.channel_id is None:
        return []
    channel = await resolve_channel(war.channel_id)
    if not isinstance(channel, discord.TextChannel):
        return []
    lines = []
    async with channel_lock(war.channel_id):
        polls = await find_war_polls(channel)
        for timestamp in current_wars(settings):
            message = polls.get(timestamp)
            if message is None:
                continue
            votes = await hydrate_votes(message)
            missing = war.team_size - len(votes[CAN_EMOJI])
            if 0 < missing <= war.max_missing:
                lines.append(f"<t:{timestamp}:t> : +{missing}")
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
        channel = await resolve_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            continue
        async with channel_lock(channel_id):
            await empty_channel(channel)
