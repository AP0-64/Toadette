"""Heures ("HH:MM"), durées et fuseaux horaires des serveurs."""
import datetime
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = ZoneInfo("Europe/Paris")

_TIME = re.compile(r"^\s*(\d{1,2})\s*(?:[:hH]\s*(\d{2})?)?\s*$")
_DURATION_PART = re.compile(r"(\d+)\s*(j|d|h|m|min)?", re.IGNORECASE)


def zone(name: str) -> ZoneInfo:
    """Fuseau horaire (Paris si le nom est inconnu)."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_TZ


def is_timezone(name: str) -> bool:
    """Le nom est-il un fuseau valide (ex. Europe/Paris, America/New_York) ?"""
    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def parse_time(text: str) -> str:
    """ "9", "9h", "9h30", "09:30" -> "09:30". ValueError si ce n'est pas une heure."""
    match = _TIME.match(text)
    if not match:
        raise ValueError(text)
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        raise ValueError(text)
    return f"{hour:02d}:{minute:02d}"


def parse_times(text: str) -> list[str]:
    """Plusieurs heures séparées par des espaces ou des virgules, triées, sans doublon."""
    parts = [p for p in re.split(r"[\s,;]+", text) if p]
    if not parts:
        raise ValueError(text)
    return sorted({parse_time(p) for p in parts})


def parse_duration(text: str) -> int:
    """ "24h", "1h30", "90m", "90", "1j" -> minutes. Un nombre seul est en minutes."""
    text = text.strip().lower().replace(" ", "")
    if not text or not re.fullmatch(r"(\d+(j|d|h|m|min)?)+", text):
        raise ValueError(text)
    # Sans unité, c'est en minutes ("1h30" : les 30 sont des minutes)
    factors = {"j": 24 * 60, "d": 24 * 60, "h": 60}
    return sum(int(value) * factors.get(unit, 1) for value, unit in _DURATION_PART.findall(text))


def format_duration(minutes: int) -> str:
    """90 -> "1h30", 1440 -> "24h", 45 -> "45min"."""
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours}h{mins:02d}"
    if hours:
        return f"{hours}h"
    return f"{mins}min"


def at_time(day: datetime.date, hhmm: str, tz: ZoneInfo) -> datetime.datetime:
    """Date + "HH:MM" dans le fuseau donné."""
    hour, minute = map(int, hhmm.split(":"))
    return datetime.datetime.combine(day, datetime.time(hour, minute), tz)


def is_due(hhmm: str, tz: ZoneInfo, last: datetime.datetime, now: datetime.datetime) -> bool:
    """L'heure "HH:MM" (dans tz) est-elle passée entre last (exclu) et now (inclus) ?"""
    days = {last.astimezone(tz).date(), now.astimezone(tz).date()}
    return any(last < at_time(day, hhmm, tz) <= now for day in days)


def last_time(hhmm: str, tz: ZoneInfo, now: datetime.datetime) -> datetime.datetime:
    """Dernière fois qu'il a été "HH:MM" (dans tz), maintenant compris."""
    today = now.astimezone(tz).date()
    moment = at_time(today, hhmm, tz)
    return moment if moment <= now else at_time(today - datetime.timedelta(days=1), hhmm, tz)
