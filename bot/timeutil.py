"""Heures ("HH:MM"), durées et fuseaux horaires des serveurs."""
import datetime
import re
import unicodedata
from functools import cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .i18n import REFERENCE, t, word_map, words

DEFAULT_TZ = ZoneInfo("Europe/Paris")


def any_of(choices: list[str]) -> str:
    """Expression régulière : un de ces mots (les plus longs d'abord). Liste vide : rien ne correspond."""
    return "|".join(re.escape(w) for w in sorted(choices, key=len, reverse=True)) or r"(?!)"


def normalize(text: str) -> str:
    """Saisie en minuscules, sans caractères « pleine chasse » (２１：００ -> 21:00)."""
    return unicodedata.normalize("NFKC", text).strip().lower()


@cache
def _time_pattern() -> re.Pattern[str]:
    """Heure écrite dans n'importe quelle langue : 21, 21h, 21h30, 21:30, 21時30分."""
    hour = any_of([":", *words(REFERENCE, "input.hour_mark")])
    minute = any_of(words(REFERENCE, "input.minute_mark"))
    return re.compile(rf"(\d{{1,2}})\s*(?:(?:{hour})\s*(?:(\d{{2}})\s*(?:{minute})?)?)?")


def _duration_units(lang: str) -> dict[str, int]:
    """Unité -> minutes, avec les mots de toutes les langues."""
    return word_map(lang, {
        "input.duration.day": 24 * 60, "input.duration.hour": 60, "input.duration.minute": 1,
    })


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
    match = _time_pattern().fullmatch(normalize(text))
    if not match:
        raise ValueError(text)
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if hour > 23 or minute > 59:
        raise ValueError(text)
    return f"{hour:02d}:{minute:02d}"


def parse_times(text: str) -> list[str]:
    """Plusieurs heures séparées par des espaces ou des virgules, triées, sans doublon."""
    parts = [p for p in re.split(r"[\s,;、，；]+", text) if p]
    if not parts:
        raise ValueError(text)
    return sorted({parse_time(p) for p in parts})


def parse_duration(text: str, lang: str = REFERENCE) -> int:
    """ "24h", "1h30", "90m", "90", "1j", "1時間30分" -> minutes. Un nombre seul est en minutes."""
    text = normalize(text).replace(" ", "")
    units = _duration_units(lang)
    part = rf"(\d+)({any_of(list(units))})?"
    if not text or not re.fullmatch(rf"(?:{part})+", text):
        raise ValueError(text)
    # Sans unité, c'est en minutes ("1h30" : les 30 sont des minutes)
    return sum(int(value) * units.get(unit, 1) for value, unit in re.findall(part, text))


def format_duration(minutes: int, lang: str) -> str:
    """90 -> "1h30", 1440 -> "24h", 45 -> "45min" (écrit selon la langue)."""
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return t(lang, "format.hours_minutes", hours=hours, minutes=f"{mins:02d}")
    if hours:
        return t(lang, "format.hours", hours=hours)
    return t(lang, "format.minutes", minutes=mins)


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
