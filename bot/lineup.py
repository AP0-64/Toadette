"""Line-up de war : peu avant la war, un sub est pingé pour chaque joueur absent du vocal.

Le staff poste la line-up dans un salon, par exemple :

    ce soir 21h war contre la cf
    host eux
    op 05
    LU @A @B @C @D @E @F
    SUB @G @H

Quelques minutes avant la war (check_before), chaque joueur de la ligne LU qui
n'est dans aucun des vocaux réglés est remplacé par un SUB tiré au hasard, pingé
dans le salon de la line-up. Rien n'est stocké : la line-up est relue dans le salon.
"""
import datetime
import random
import re
import time
from dataclasses import dataclass

import discord

from .client import client
from .polls import resolve_channel
from .settings import GuildSettings
from .timeutil import ZoneInfo, at_time, zone

MENTION = re.compile(r"<@!?(\d+)>")
TIMESTAMP = re.compile(r"<t:(\d+)(?::[a-zA-Z])?>")
# "21h", "21h30", "21:00" (pas "21 host" ni "op 05")
HOUR = re.compile(r"(?<![\d:])([01]?\d|2[0-3])(?:h([0-5]\d)?(?![a-zA-Z\d])|:([0-5]\d)(?!\d))")
LU_LINE = re.compile(r"^\s*(?:lu|line[\s-]?up)\b", re.IGNORECASE)
SUB_LINE = re.compile(r"^\s*subs?\b", re.IGNORECASE)

# Marge après l'heure de vérification : un redémarrage plus tard ne repinge pas
CHECK_GRACE = 2 * 60
# Wars déjà vérifiées : (serveur, heure de la war)
_checked: set[tuple[int, int]] = set()


@dataclass
class Lineup:
    """Une line-up lue dans le salon."""
    timestamp: int  # Heure de la war
    players: list[int]  # Ligne LU
    subs: list[int]  # Ligne SUB


def war_time(
    content: str, posted: datetime.datetime, tz: ZoneInfo, default_time: str | None
) -> int | None:
    """Heure de la war : timestamp Discord, sinon "21h" / "21:00", sinon l'heure par défaut.

    L'heure est celle du jour où la line-up a été postée (le lendemain si elle est déjà passée).
    """
    stamp = TIMESTAMP.search(content)
    if stamp:
        return int(stamp.group(1))
    match = HOUR.search(MENTION.sub(" ", content))
    if match:
        hhmm = f"{int(match.group(1)):02d}:{match.group(2) or match.group(3) or '00'}"
    elif default_time:
        hhmm = default_time
    else:
        return None
    local = posted.astimezone(tz)
    war = at_time(local.date(), hhmm, tz)
    if war < local - datetime.timedelta(hours=1):
        war += datetime.timedelta(days=1)
    return int(war.timestamp())


def parse_lineup(
    content: str, posted: datetime.datetime, tz: ZoneInfo, default_time: str | None
) -> Lineup | None:
    """Line-up du message (None s'il n'a pas de ligne LU avec des joueurs, ou pas d'heure).

    Les mentions sont rangées dans la dernière section ouverte (LU ou SUB) : la
    liste peut donc continuer sur les lignes suivantes.
    """
    players: list[int] = []
    subs: list[int] = []
    current: list[int] | None = None
    for line in content.splitlines():
        if LU_LINE.match(line):
            current = players
        elif SUB_LINE.match(line):
            current = subs
        if current is not None:
            current.extend(int(m) for m in MENTION.findall(line) if int(m) not in current)
    if not players:
        return None
    timestamp = war_time(content, posted, tz, default_time)
    if timestamp is None:
        return None
    return Lineup(timestamp, players, [s for s in subs if s not in players])


async def read_lineups(channel: discord.TextChannel, settings: GuildSettings) -> dict[int, Lineup]:
    """Line-ups des dernières 24h, par heure de war (la plus récente l'emporte)."""
    tz = zone(settings.timezone)
    since = discord.utils.utcnow() - datetime.timedelta(days=1)
    lineups: dict[int, Lineup] = {}
    async for message in channel.history(limit=50, after=since, oldest_first=True):
        if message.author.bot:
            continue
        lineup = parse_lineup(message.content, message.created_at, tz, settings.lineup.default_time)
        if lineup is not None:
            lineups[lineup.timestamp] = lineup
    return lineups


def voice_members(guild: discord.Guild, voice_ids: list[int]) -> set[int]:
    """Ids des membres présents dans les vocaux."""
    present: set[int] = set()
    for voice_id in voice_ids:
        channel = guild.get_channel(voice_id)
        if isinstance(channel, (discord.VoiceChannel, discord.StageChannel)):
            present.update(channel.voice_states)
    return present


async def check_lineups(settings: GuildSettings) -> None:
    """Vérifie le vocal des wars dont c'est l'heure (check_before minutes avant)."""
    lineup_settings = settings.lineup
    if lineup_settings.channel_id is None or not lineup_settings.voice_ids:
        return
    guild = client.get_guild(settings.guild_id)
    channel = await resolve_channel(lineup_settings.channel_id)
    if guild is None or not isinstance(channel, discord.TextChannel):
        return

    now = time.time()
    try:
        lineups = await read_lineups(channel, settings)
    except discord.HTTPException as e:
        print(f"Impossible de relire la line-up ({channel.id}) : {e}")
        return
    for timestamp, lineup in lineups.items():
        check_at = timestamp - lineup_settings.check_before * 60
        key = (settings.guild_id, timestamp)
        if key in _checked or not check_at <= now < min(check_at + CHECK_GRACE, timestamp):
            continue
        _checked.add(key)
        await call_subs(channel, lineup, voice_members(guild, lineup_settings.voice_ids), settings)


async def call_subs(
    channel: discord.TextChannel, lineup: Lineup, present: set[int], settings: GuildSettings
) -> None:
    """Pinge un sub au hasard pour chaque joueur absent (autant que de subs dispo)."""
    absent = [p for p in lineup.players if p not in present]
    if not absent:
        return
    if not lineup.subs:
        print(f"War {lineup.timestamp} : {len(absent)} absent(s) mais aucun sub ({channel.id})")
        return
    chosen = random.sample(lineup.subs, min(len(absent), len(lineup.subs)))
    for sub in chosen:
        text = (
            settings.lineup.text
            .replace("{sub}", f"<@{sub}>")
            .replace("{heure}", f"<t:{lineup.timestamp}:t>")
        )
        if f"<@{sub}>" not in text:
            text = f"<@{sub}> {text}"  # Le message ne nomme pas le sub : il est pingé quand même
        try:
            await channel.send(
                text[:2000], allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False)
            )
        except discord.HTTPException as e:
            print(f"Impossible de pinger le sub ({channel.id}) : {e}")


def forget_old_checks() -> None:
    """Oublie les wars passées depuis plus d'un jour."""
    limit = time.time() - 24 * 3600
    for key in [k for k in _checked if k[1] < limit]:
        _checked.discard(key)
