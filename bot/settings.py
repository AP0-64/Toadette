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

LANGUAGES = {"fr": "Français", "en": "English", "fr_en": "Français + English"}
DEFAULT_PLANNING_AUTHOR = "MK8DX 150cc Lounge #sq-schedule"


@dataclass
class Reminder:
    """Message envoyé tous les jours à une heure donnée (heure du serveur)."""
    time: str  # "HH:MM"
    text: str  # Peut contenir des mentions (@Rôle ou <@&id>) et plusieurs lignes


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
    language: str = "fr"  # Clé de LANGUAGES : bouton Copier, messages, lobbies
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
    polls_time: str = "23:35"  # Sondages des SQ des 24h suivantes
    lobby_before: int = 60  # minutes avant l'event : ouverture du lobby
    cleanup_after: int = 4 * 60  # minutes après le début : suppression du lobby
    registration_url: str = ""
    pings: list[Reminder] = field(default_factory=list)  # Rappels quotidiens


@dataclass
class WarSettings(PollSettings):
    """Wars : sondages quotidiens, rappels et joueurs manquants."""
    title: str = "War"
    hours: list[str] = field(default_factory=lambda: ["20:00", "21:00", "22:00", "23:00"])
    polls_time: str = "23:35"  # Sondages des wars des 24h suivantes
    reminders: list[Reminder] = field(default_factory=lambda: [
        Reminder("09:00", "Oubliez pas de voter"),
        Reminder("13:00", "Oubliez pas de mettre vos dispos"),
    ])
    missing_time: str | None = "17:00"  # None : pas de message des joueurs manquants
    team_size: int = 6
    max_missing: int = 3
    missing_text: str = "{manquants}"


LINEUP_TEXT = "{sub} il manque quelqu'un pour la war de {heure}, viens en vocal !"
LINEUP_TEXT_EN = "Someone is missing for the {heure} war, join the voice channel!"


@dataclass
class LineupSettings:
    """Line-up de war écrite par le staff : un sub pingé pour chaque joueur absent du vocal."""
    channel_id: int | None = None  # Salon où le staff poste la line-up (LU / SUB)
    voice_ids: list[int] = field(default_factory=list)  # Vocaux où les joueurs doivent être
    check_before: int = 9  # minutes avant la war : vérification du vocal
    default_time: str | None = None  # Heure de la war si la line-up n'en donne pas
    text: str = LINEUP_TEXT  # {sub} = le remplaçant pingé, {heure} = l'heure de la war


@dataclass
class PurgeSettings:
    """Nettoyage quotidien de salons (messages épinglés conservés)."""
    channel_ids: list[int] = field(default_factory=list)
    time: str | None = "23:30"  # None : pas de nettoyage


@dataclass
class StatusSettings:
    """Messages envoyés quand le bot s'allume et quand il s'éteint."""
    channel_id: int | None = None  # None : aucun message
    online_text: str = "✅ Toadette est en ligne."
    offline_text: str = "💤 Toadette se désactive."


@dataclass
class UpdateSettings:
    """Annonce des mises à jour du bot."""
    channel_id: int | None = None  # None : pas d'annonce
    language: str = "fr"  # Clé de LANGUAGES
    seen: str | None = None  # Empreinte du code déjà annoncée à ce serveur
    seen_changelog: str | None = None  # Dernière entrée du journal déjà annoncée


@dataclass
class GuildSettings:
    """Tous les réglages d'un serveur."""
    guild_id: int
    timezone: str = "Europe/Paris"
    sq: SQSettings = field(default_factory=SQSettings)
    war: WarSettings = field(default_factory=WarSettings)
    purge: PurgeSettings = field(default_factory=PurgeSettings)
    lineup: LineupSettings = field(default_factory=LineupSettings)
    status: StatusSettings = field(default_factory=StatusSettings)
    updates: UpdateSettings = field(default_factory=UpdateSettings)
    reminders: list[CustomReminder] = field(default_factory=list)


def _build(cls, data: dict[str, Any]):
    """Instancie la dataclass en ignorant les clés inconnues (anciennes versions)."""
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in known})


def _reminder(data: dict[str, Any] | Reminder) -> Reminder:
    """Message relu du JSON (déjà un Reminder si c'est la valeur par défaut)."""
    return data if isinstance(data, Reminder) else _build(Reminder, data)


def from_dict(data: dict[str, Any]) -> GuildSettings:
    """Réglages relus depuis le JSON de la base (les champs absents prennent leur défaut)."""
    sq = _build(SQSettings, data.get("sq", {}))
    sq.pings = [_reminder(r) for r in sq.pings]
    war = _build(WarSettings, data.get("war", {}))
    war.reminders = [_reminder(r) for r in war.reminders]
    return GuildSettings(
        guild_id=data["guild_id"],
        timezone=data.get("timezone", "Europe/Paris"),
        sq=sq,
        war=war,
        purge=_build(PurgeSettings, data.get("purge", {})),
        # Serveurs enregistrés avant la line-up : ils reçoivent leurs réglages d'origine
        lineup=(
            _build(LineupSettings, data["lineup"]) if "lineup" in data
            else initial_lineup(data["guild_id"])
        ),
        status=_build(StatusSettings, data.get("status", {})),
        updates=_build(UpdateSettings, data.get("updates", {})),
        reminders=[_build(CustomReminder, r) for r in data.get("reminders", [])],
    )


# --- Base de données ----------------------------------------------------------

_cache: dict[int, GuildSettings] = {}
_db: sqlite3.Connection | None = None


def init_db() -> None:
    """Ouvre la base, la crée si besoin (avec les réglages d'origine) et charge tout."""
    global _db  # pylint: disable=global-statement
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    _db = sqlite3.connect(DB_PATH)
    _db.execute("CREATE TABLE IF NOT EXISTS guilds (guild_id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    # Votes des sondages (war et SQ, malgré le nom) : Discord ne les garde pas, contrairement aux réactions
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

    rows = _db.execute("SELECT data FROM guilds").fetchall()
    if not rows:
        for settings in initial_settings():
            save_settings(settings)
        return
    for (data,) in rows:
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
    if _db is None:
        raise RuntimeError("init_db() n'a pas été appelé")
    _db.execute(
        "INSERT INTO guilds (guild_id, data) VALUES (?, ?) "
        "ON CONFLICT(guild_id) DO UPDATE SET data = excluded.data",
        (settings.guild_id, json.dumps(asdict(settings), ensure_ascii=False)),
    )
    _db.commit()


# --- Réglages d'origine -------------------------------------------------------

def initial_lineup(guild_id: int) -> LineupSettings:
    """Line-up des 2 serveurs d'origine (désactivée pour les autres)."""
    if guild_id == 1374645694618665060:
        return LineupSettings(
            channel_id=1395709948318711829,
            voice_ids=[1379064354300887081, 1379064567165878355],
            text=f"{LINEUP_TEXT}\n{LINEUP_TEXT_EN}",
        )
    if guild_id == 1342045498554712118:
        return LineupSettings(
            channel_id=1342050909877829713,
            voice_ids=[1342050880484020284, 1342050882996535372],
        )
    return LineupSettings()


def initial_settings() -> list[GuildSettings]:
    """Les 2 serveurs configurés avant les réglages par serveur, repris tels quels."""
    lounge_pings = [Reminder("09:00", "@Lounge"), Reminder("16:00", "@Lounge")]
    authors = ["ap0_64", DEFAULT_PLANNING_AUTHOR]
    registration = "https://discord.com/channels/445404006177570829/772517883107475516"

    def war(channel_id: int, roles: str, english: bool) -> WarSettings:
        vote = "Oubliez pas de voter" + ("\nDon't forget to vote" if english else "")
        dispo = "Oubliez pas de mettre vos dispos" + (
            "\nDon't forget to set your availability" if english else ""
        )
        return WarSettings(
            channel_id=channel_id,
            language="fr_en" if english else "fr",
            reminders=[
                Reminder("23:40", roles),
                Reminder("09:00", f"{vote}\n{roles}"),
                Reminder("13:00", f"{dispo}\n{roles}"),
            ],
            missing_text=f"{{manquants}}\n{roles}",
        )

    return [
        GuildSettings(
            guild_id=1374645694618665060,
            sq=SQSettings(
                channel_id=1553710725241765889,
                planning_authors=authors,
                registration_url=registration,
                pings=lounge_pings,
            ),
            war=war(1378729909224210538, "<@&1374702249531543553> <@&1374688737111310367>", True),
            purge=PurgeSettings(
                channel_ids=[1378729909224210538, 1395709948318711829, 1439239489334677504],
            ),
            lineup=initial_lineup(1374645694618665060),
        ),
        GuildSettings(
            guild_id=1342045498554712118,
            sq=SQSettings(
                channel_id=1553721228194226266,
                planning_authors=authors,
                registration_url=registration,
                pings=list(lounge_pings),
            ),
            war=war(1342050908195782707, "<@&1342050846736646206> <@&1342050845750988852>", False),
            purge=PurgeSettings(
                channel_ids=[1342050908195782707, 1342050909877829713, 1342050927485521962],
            ),
            lineup=initial_lineup(1342045498554712118),
        ),
    ]
