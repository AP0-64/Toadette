"""Réglages de chaque serveur, gardés dans une base SQLite.

Une ligne par serveur : son id et ses réglages en JSON. Tout est chargé en mémoire
au démarrage, et chaque modification est écrite tout de suite dans la base.
"""
import json
import os
import sqlite3
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

DB_PATH = Path(os.getenv("TOADETTE_DB", "data/toadette.db"))

DEFAULT_PLANNING_AUTHOR = "MK8DX 150cc Lounge #sq-schedule"


@dataclass
class Reminder:
    """Message envoyé tous les jours à une heure donnée (heure du serveur)."""
    time: str  # "HH:MM"
    text: str = ""  # Peut contenir des mentions (@Rôle ou <@&id>) et plusieurs lignes
    preset: str = ""  # Message par défaut (clé default.reminder.*), dans la langue du serveur : text est vide


@dataclass
class CustomReminder:
    """Rappel libre : dans n'importe quel salon, une fois ou répété (reminders.py)."""
    id: int
    channel_id: int
    text: str
    start: str  # Première date "AAAA-MM-JJTHH:MM", heure du serveur : les répétitions partent de là
    next_at: int  # Timestamp du prochain envoi
    every: int = 0  # Répété tous les « every » « unit ». 0 : une seule fois
    unit: str = "day"  # "hour", "day", "week" ou "month"


@dataclass
class PollSettings:
    """Ce qui est commun aux sondages de war et de SQ."""
    channel_id: int | None = None
    polls_time: str = "23:35"  # Sondages des 24h suivantes
    sub: bool = True  # Catégorie ❕ Can sub
    dropped: bool = True  # Catégorie ✖️ Dropped
    drop_window: int = 120  # minutes : Can/Can sub -> Can't plus tard = Dropped
    drop_channel_id: int | None = None  # Salon du staff : drops avec leur raison (None : pas de raison demandée)
    copy_button: bool = True  # Bouton Copier sous les sondages


@dataclass
class SQSettings(PollSettings):
    """SQ : sondages du jour tirés du planning, lobbies et rappels."""
    sub: bool = False
    dropped: bool = False
    planning_authors: list[str] = field(default_factory=lambda: [DEFAULT_PLANNING_AUTHOR])
    clean_time: str | None = "23:30"  # Le salon est vidé (None : jamais)
    lobby_before: int = 60  # minutes avant l'event : ouverture du lobby
    cleanup_after: int = 4 * 60  # minutes après le début : suppression du lobby
    registration_url: str = ""
    pings: list[Reminder] = field(default_factory=list)  # Rappels quotidiens


@dataclass
class WarSettings(PollSettings):
    """Wars : sondages quotidiens, rappels et joueurs manquants."""
    title: str = "War"
    hours: list[str] = field(default_factory=lambda: ["20:00", "21:00", "22:00", "23:00"])
    reminders: list[Reminder] = field(default_factory=lambda: [
        Reminder("09:00", preset="vote"),
        Reminder("13:00", preset="availability"),
    ])
    missing_time: str | None = "17:00"  # None : pas de message des joueurs manquants
    team_size: int = 6
    max_missing: int = 3
    missing_text: str = "{manquants}"


@dataclass
class LineupSettings:
    """Line-up de war écrite par le staff : un sub pingé pour chaque joueur absent du vocal."""
    channel_id: int | None = None  # Salon où le staff poste la line-up (LU / SUB)
    voice_ids: list[int] = field(default_factory=list)  # Vocaux où les joueurs doivent être
    check_before: int = 9  # minutes avant la war : vérification du vocal
    default_time: str | None = None  # Heure de la war si la line-up n'en donne pas
    # {sub} = le remplaçant pingé, {heure} = l'heure de la war
    text: str | None = None  # None : message par défaut, dans la langue du serveur


@dataclass
class PurgeSettings:
    """Nettoyage quotidien de salons (messages épinglés conservés)."""
    channel_ids: list[int] = field(default_factory=list)
    time: str | None = "23:30"  # None : pas de nettoyage


@dataclass
class StatusSettings:
    """Messages envoyés quand le bot s'allume et quand il s'éteint."""
    channel_id: int | None = None  # None : aucun message
    online_text: str | None = None  # None : message par défaut, dans la langue du serveur
    offline_text: str | None = None


@dataclass
class UpdateSettings:
    """Annonce des mises à jour du bot."""
    channel_id: int | None = None  # None : pas d'annonce
    seen: str | None = None  # Empreinte du code déjà annoncée à ce serveur
    seen_changelog: str | None = None  # Dernière entrée du journal déjà annoncée


@dataclass
class GuildSettings:
    """Tous les réglages d'un serveur."""
    guild_id: int
    timezone: str = "Europe/Paris"
    language: str | None = None  # Choisie avec /toadette langue. None : celle du serveur dans Discord
    sq: SQSettings = field(default_factory=SQSettings)
    war: WarSettings = field(default_factory=WarSettings)
    purge: PurgeSettings = field(default_factory=PurgeSettings)
    lineup: LineupSettings = field(default_factory=LineupSettings)
    status: StatusSettings = field(default_factory=StatusSettings)
    updates: UpdateSettings = field(default_factory=UpdateSettings)
    reminders: list[CustomReminder] = field(default_factory=list)

    def polls(self, section: str) -> PollSettings:
        """Réglages des sondages de la section ("war" ou "sq")."""
        return self.war if section == "war" else self.sq

    def daily_reminders(self, section: str) -> list[Reminder]:
        """Rappels quotidiens de la section ("war" ou "sq")."""
        return self.war.reminders if section == "war" else self.sq.pings


def _build(cls, data: dict[str, Any]):
    """Instancie la dataclass en ignorant les clés inconnues (anciennes versions)."""
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in known})


def _reminder(data: dict[str, Any] | Reminder) -> Reminder:
    """Message relu du JSON (déjà un Reminder si c'est la valeur par défaut)."""
    return data if isinstance(data, Reminder) else _build(Reminder, data)


# Messages par défaut enregistrés tels quels, en français, avant l'arrivée des langues
_OLD_REMINDERS = {"Oubliez pas de voter": "vote", "Oubliez pas de mettre vos dispos": "availability"}
_OLD_TEXTS = {
    ("lineup", "text"): "{sub} il manque quelqu'un pour la war de {heure}, viens en vocal !",
    ("status", "online_text"): "✅ Toadette est en ligne.",
    ("status", "offline_text"): "💤 Toadette se désactive.",
}


def migrate(data: dict[str, Any]) -> dict[str, Any]:
    """Réglages d'avant la langue unique du serveur : elle est tirée des anciennes langues par section.

    Celle de War, puis SQ, puis Mises à jour, en commençant par les sections activées. « Français +
    English » devient français. Les messages par défaut jamais modifiés suivront la langue du serveur.
    """
    if "language" in data:
        return data
    data = json.loads(json.dumps(data))  # Copie : l'original n'est pas modifié
    sections = [data.get(name) or {} for name in ("war", "sq", "updates")]
    first = next((s for s in sections if s.get("channel_id")), sections[0])
    data["language"] = "en" if first.get("language") == "en" else "fr"
    for (section, name), old in _OLD_TEXTS.items():
        if (data.get(section) or {}).get(name) == old:
            data[section][name] = None
    for reminder in sections[0].get("reminders", []):
        if reminder.get("text") in _OLD_REMINDERS:
            reminder["preset"] = _OLD_REMINDERS[reminder["text"]]
            reminder["text"] = ""
    return data


def from_dict(data: dict[str, Any]) -> GuildSettings:
    """Réglages relus depuis le JSON de la base (les champs absents prennent leur défaut)."""
    data = migrate(data)
    sq = _build(SQSettings, data.get("sq", {}))
    sq.pings = [_reminder(r) for r in sq.pings]
    war = _build(WarSettings, data.get("war", {}))
    war.reminders = [_reminder(r) for r in war.reminders]
    return GuildSettings(
        guild_id=data["guild_id"],
        timezone=data.get("timezone", "Europe/Paris"),
        language=data["language"],
        sq=sq,
        war=war,
        purge=_build(PurgeSettings, data.get("purge", {})),
        lineup=_build(LineupSettings, data.get("lineup", {})),
        status=_build(StatusSettings, data.get("status", {})),
        updates=_build(UpdateSettings, data.get("updates", {})),
        reminders=[_build(CustomReminder, r) for r in data.get("reminders", [])],
    )


# --- Base de données ----------------------------------------------------------

_cache: dict[int, GuildSettings] = {}
_db: sqlite3.Connection | None = None


def init_db() -> None:
    """Ouvre la base, la crée si besoin et charge tout."""
    global _db  # pylint: disable=global-statement
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _db = sqlite3.connect(DB_PATH)
    _db.execute("CREATE TABLE IF NOT EXISTS guilds (guild_id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    # Votes des sondages (war et SQ, malgré le nom) : Discord ne les garde pas
    _db.execute(
        "CREATE TABLE IF NOT EXISTS war_votes (message_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
        "emoji TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY (message_id, user_id))"
    )
    # Dernier planning SQ de chaque serveur : son message est supprimé quand le salon est vidé
    _db.execute(
        "CREATE TABLE IF NOT EXISTS sq_planning (guild_id INTEGER PRIMARY KEY, "
        "channel_id INTEGER NOT NULL, message_id INTEGER NOT NULL, events TEXT NOT NULL)"
    )
    _db.commit()

    for (data,) in _db.execute("SELECT data FROM guilds"):
        settings = from_dict(json.loads(data))
        _cache[settings.guild_id] = settings


def database() -> sqlite3.Connection:
    """Connexion à la base (après init_db)."""
    if _db is None:
        raise RuntimeError("init_db() n'a pas été appelé")
    return _db


def get_settings(guild_id: int) -> GuildSettings:
    """Réglages du serveur (par défaut s'il n'a encore rien réglé, sans les enregistrer)."""
    if guild_id not in _cache:
        _cache[guild_id] = GuildSettings(guild_id)
    return _cache[guild_id]


def all_settings() -> list[GuildSettings]:
    """Réglages de tous les serveurs connus."""
    return list(_cache.values())


def save_settings(settings: GuildSettings) -> None:
    """Enregistre les réglages du serveur."""
    _cache[settings.guild_id] = settings
    db = database()
    db.execute(
        "INSERT INTO guilds (guild_id, data) VALUES (?, ?) "
        "ON CONFLICT(guild_id) DO UPDATE SET data = excluded.data",
        (settings.guild_id, json.dumps(asdict(settings), ensure_ascii=False)),
    )
    db.commit()
