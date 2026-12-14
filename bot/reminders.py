"""Rappels libres : un message dans un salon, à une date et une heure, répété ou non.

Les dates sont à l'heure du serveur. Les répétitions partent de la première date :
un rappel mensuel du 31 tombe le dernier jour des mois plus courts, puis revient au 31.
"""
import calendar
import datetime
import re
import time
from zoneinfo import ZoneInfo

from .settings import CustomReminder, GuildSettings, save_settings
from .text import send_text, tr
from .timeutil import parse_time, zone

MAX_REMINDERS = 25  # Taille max d'un menu Discord
# Retard accepté (redémarrage du bot…). Au-delà, l'envoi manqué est sauté.
GRACE = 60 * 60

WEEKDAYS = [
    ("lundi", "monday"), ("mardi", "tuesday"), ("mercredi", "wednesday"), ("jeudi", "thursday"),
    ("vendredi", "friday"), ("samedi", "saturday"), ("dimanche", "sunday"),
]
# (unité, mots acceptés)
_UNITS = [
    ("hour", r"h|heures?|hours?"),
    ("day", r"j|d|jours?|days?"),
    ("week", r"w|sem|semaines?|weeks?"),
    ("month", r"mois|months?"),
]
_REPEAT = re.compile(
    r"(?:(?:tous les|toutes les|tout les|chaque|every|each)\s+)?(\d{1,3})?\s*("
    + "|".join(words for _, words in _UNITS) + r")"
)
_NO_REPEAT = {"", "0", "non", "no", "off", "jamais", "never", "aucune", "none", "une fois", "once"}


# --- Lecture de ce que la personne écrit ----------------------------------------

def parse_repeat(text: str) -> tuple[int, str]:
    """ "non" -> (0, "day"), "2 semaines" / "toutes les 2 semaines" -> (2, "week"). Sinon ValueError."""
    text = " ".join(text.lower().split())
    if text in _NO_REPEAT:
        return 0, "day"
    match = _REPEAT.fullmatch(text)
    if not match:
        raise ValueError(text)
    every = int(match.group(1) or 1)
    if every < 1:
        raise ValueError(text)
    unit = next(unit for unit, words in _UNITS if re.fullmatch(words, match.group(2)))
    return every, unit


def parse_start(day: str, hhmm: str, now: datetime.datetime) -> datetime.datetime:
    """Jour et heure -> date à l'heure du serveur (now : maintenant, dans son fuseau).

    Jour : "25/12", "25/12/2026", "2026-12-25", "aujourd'hui", "demain" ou un jour de la
    semaine (le prochain). Vide : la prochaine fois qu'il est cette heure. ValueError si
    ce n'est pas un jour, ou s'il est déjà passé.
    """
    moment = datetime.time.fromisoformat(parse_time(hhmm))
    text = day.strip().lower().replace("’", "'")
    today, current = now.date(), now.replace(tzinfo=None)

    def at(date: datetime.date) -> datetime.datetime:
        return datetime.datetime.combine(date, moment)

    def days(count: int) -> datetime.date:
        return today + datetime.timedelta(days=count)

    weekday = next((i for i, names in enumerate(WEEKDAYS) if text in names), None)
    short = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})", text)
    full = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
    if text in ("", "aujourd'hui", "today"):
        result = at(today)
        if not text and result <= current:
            result = at(days(1))
    elif text in ("demain", "tomorrow"):
        result = at(days(1))
    elif weekday is not None:
        result = at(days((weekday - today.weekday()) % 7))
        if result <= current:
            result += datetime.timedelta(days=7)
    elif short:
        result = None
        for year in range(today.year, today.year + 9):  # 9 ans : 29/02 compris
            try:
                candidate = at(datetime.date(year, int(short.group(2)), int(short.group(1))))
            except ValueError:
                continue
            if candidate > current:
                result = candidate
                break
        if result is None:
            raise ValueError(day)
    elif full:
        result = at(datetime.date(int(full.group(3)), int(full.group(2)), int(full.group(1))))
    else:
        result = at(datetime.date.fromisoformat(text))
    if result <= current:
        raise ValueError(day)
    return result


def repeat_text(reminder: CustomReminder, lang: str) -> str:
    """ "une seule fois", "toutes les 2 semaines"… """
    n = reminder.every
    if not n:
        return tr(lang, "une seule fois", "once")
    french = {
        "hour": ("toutes les heures", f"toutes les {n} heures"),
        "day": ("tous les jours", f"tous les {n} jours"),
        "week": ("toutes les semaines", f"toutes les {n} semaines"),
        "month": ("tous les mois", f"tous les {n} mois"),
    }[reminder.unit][n > 1]
    english = f"every {reminder.unit}" if n == 1 else f"every {n} {reminder.unit}s"
    return tr(lang, french, english)


# --- Dates ----------------------------------------------------------------------

def occurrence(start: datetime.datetime, every: int, unit: str, count: int, tz: ZoneInfo) -> int:
    """Timestamp du count-ième envoi (0 = le premier). Même heure affichée malgré l'heure d'été."""
    if unit == "hour":
        return int(start.replace(tzinfo=tz).timestamp()) + count * every * 3600
    if unit == "month":
        months = start.month - 1 + count * every
        year, month = start.year + months // 12, months % 12 + 1
        day = min(start.day, calendar.monthrange(year, month)[1])
        date = start.replace(year=year, month=month, day=day)
    else:
        date = start + datetime.timedelta(days=count * every * (7 if unit == "week" else 1))
    return int(date.replace(tzinfo=tz).timestamp())


def next_occurrence(reminder: CustomReminder, tz: ZoneInfo, after: float) -> int | None:
    """Premier envoi strictement après « after » (None : plus aucun)."""
    start = datetime.datetime.fromisoformat(reminder.start)
    first = occurrence(start, reminder.every, reminder.unit, 0, tz)
    if first > after:
        return first
    if not reminder.every:
        return None
    # Estimation par défaut, puis on avance jusqu'au bon envoi
    longest = {"hour": 3600, "day": 86400, "week": 7 * 86400, "month": 31 * 86400}[reminder.unit]
    count = max(0, int(after - first) // (longest * reminder.every) - 1)
    while (stamp := occurrence(start, reminder.every, reminder.unit, count, tz)) <= after:
        count += 1
    return stamp


# --- Ajout, retrait, envoi --------------------------------------------------------

def put_reminder(
    settings: GuildSettings, channel_id: int, text: str, start: datetime.datetime,
    repeat: tuple[int, str], reminder_id: int | None = None,
) -> CustomReminder:
    """Ajoute le rappel (ou remplace celui de cet id) dans les réglages, sans enregistrer."""
    others = [r for r in settings.reminders if r.id != reminder_id]
    reminder = CustomReminder(
        id=reminder_id or max((r.id for r in others), default=0) + 1,
        channel_id=channel_id,
        text=text,
        start=start.isoformat(timespec="minutes"),
        next_at=int(start.replace(tzinfo=zone(settings.timezone)).timestamp()),
        every=repeat[0],
        unit=repeat[1],
    )
    settings.reminders = sorted([*others, reminder], key=lambda r: r.next_at)
    return reminder


def change_timezone(settings: GuildSettings, name: str) -> None:
    """Change le fuseau du serveur : les rappels gardent leur date et leur heure affichées."""
    old, new = zone(settings.timezone), zone(name)
    settings.timezone = name
    for reminder in settings.reminders:
        shown = datetime.datetime.fromtimestamp(reminder.next_at, old)
        reminder.next_at = int(shown.replace(tzinfo=new).timestamp())
    settings.reminders.sort(key=lambda r: r.next_at)


async def send_due_reminders(settings: GuildSettings, now: float) -> None:
    """Envoie les rappels dont c'est l'heure, puis prépare le prochain envoi (ou les efface)."""
    due = [r for r in settings.reminders if r.next_at <= now]
    if not due:
        return
    sending = [r for r in due if now - r.next_at <= GRACE]
    for reminder in due:
        if reminder not in sending:
            print(f"Rappel {reminder.id} du serveur {settings.guild_id} manqué (bot éteint), non envoyé.")
        stamp = next_occurrence(reminder, zone(settings.timezone), now)
        if stamp is None:
            settings.reminders.remove(reminder)
        else:
            reminder.next_at = stamp
    settings.reminders.sort(key=lambda r: r.next_at)
    save_settings(settings)  # Avant l'envoi : jamais envoyé deux fois
    for reminder in sending:
        await send_text(reminder.channel_id, reminder.text)
