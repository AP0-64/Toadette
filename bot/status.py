"""Messages d'allumage et d'arrêt, et alerte au propriétaire après un arrêt brutal.

- Arrêt propre (Ctrl+C, docker stop) : chaque serveur reçoit son message d'arrêt.
- Erreur Python qui arrête le bot : messages d'arrêt et alerte envoyés tout de suite,
  si Discord répond encore.
- kill -9, coupure de courant, NAS planté : le bot ne peut rien écrire sur le moment.
  Il écrit un signe de vie chaque minute dans data/heartbeat, effacé à l'arrêt propre.
  S'il le retrouve en démarrant, l'arrêt était brutal : il envoie alors (en retard)
  les messages d'arrêt et une alerte au propriétaire (TOADETTE_OWNER_CHANNEL).

Tout cela n'est actif que si TOADETTE_STATUS_MESSAGES=1 (mis dans compose.yaml, donc
seulement pour le Docker du NAS) : un lancement en local n'envoie rien à personne.
"""
import asyncio
import os
import time

import discord

from .client import client, text_channel
from .config import owner_channel_id
from .config import status_messages_enabled as enabled
from .i18n import REFERENCE, t
from .settings import DB_PATH, all_settings, get_settings
from .text import guild_language, send_text, status_text
from .updates import announce_update

# Temps maximum pour envoyer les messages d'arrêt (docker stop tue au bout de 10 s)
OFFLINE_TIMEOUT = 8
HEARTBEAT_PATH = DB_PATH.parent / "heartbeat"
HEARTBEAT_EVERY = 60  # secondes

# Dernier signe de vie du lancement précédent (None : il s'était arrêté proprement)
_crashed_at: float | None = None
# Propriétaire du bot, pingé dans les alertes (lu au démarrage)
_owner_id: int | None = None


# --- Signe de vie -------------------------------------------------------------

def read_previous_run() -> None:
    """Au lancement, avant tout : le lancement précédent s'est-il arrêté brutalement ?"""
    global _crashed_at  # pylint: disable=global-statement
    if not enabled():
        print("Messages d'allumage / d'arrêt désactivés (TOADETTE_STATUS_MESSAGES absent)")
        return
    try:
        _crashed_at = float(HEARTBEAT_PATH.read_text(encoding="utf-8").strip())
    except FileNotFoundError:
        pass  # Arrêt propre
    except (OSError, ValueError):
        _crashed_at = time.time()  # Fichier illisible : arrêt brutal, heure inconnue
    write_heartbeat()


def write_heartbeat() -> None:
    """Signe de vie (écrit dans un fichier temporaire puis renommé : jamais à moitié écrit)."""
    try:
        HEARTBEAT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = HEARTBEAT_PATH.with_suffix(".tmp")
        tmp.write_text(str(int(time.time())), encoding="utf-8")
        os.replace(tmp, HEARTBEAT_PATH)
    except OSError as e:
        print(f"Impossible d'écrire le signe de vie : {e}")


async def heartbeat_loop() -> None:
    """Signe de vie chaque minute, tant que le bot tourne."""
    if not enabled():
        return
    while True:
        await asyncio.sleep(HEARTBEAT_EVERY)
        write_heartbeat()


def clear_heartbeat() -> None:
    """Arrêt propre (ou arrêt déjà signalé) : rien à signaler au prochain démarrage."""
    try:
        HEARTBEAT_PATH.unlink(missing_ok=True)
    except OSError as e:
        print(f"Impossible d'effacer le signe de vie : {e}")


# --- Envoi --------------------------------------------------------------------

async def announce(online: bool) -> None:
    """Prévient chaque serveur qui a choisi un salon d'état."""
    jobs = [
        send_text(s.status.channel_id, status_text(s, online))
        for s in all_settings()
        if s.status.channel_id is not None
    ]
    if not jobs:
        return
    try:
        await asyncio.wait_for(asyncio.gather(*jobs), timeout=None if online else OFFLINE_TIMEOUT)
    except asyncio.TimeoutError:
        print("Messages d'arrêt pas tous envoyés à temps")


async def alert_owner(key: str, **values: str) -> bool:
    """Alerte (clé de traduction) dans le salon du propriétaire, avec un ping pour être notifié. True s'il n'y a plus rien à envoyer."""
    channel_id = owner_channel_id()
    if channel_id is None:
        return True  # Pas de salon réglé : pas d'alerte
    channel = await text_channel(channel_id)
    language = guild_language(get_settings(channel.guild.id)) if channel else REFERENCE
    ping = f"<@{_owner_id}> " if _owner_id else ""
    return await send_text(channel_id, f"{ping}{t(language, key, **values)}")


async def fetch_owner_id() -> int | None:
    """Propriétaire du bot (ou de l'équipe qui le possède), demandé à Discord. None s'il est inconnu."""
    try:
        info = await client.application_info()
    except discord.HTTPException:
        return None
    owner = info.team.owner if info.team else info.owner
    return owner.id if owner else None


# --- Démarrage et arrêts ------------------------------------------------------

async def on_startup() -> None:
    """Au premier on_ready : après un arrêt brutal, alerte et messages d'arrêt en retard."""
    global _owner_id  # pylint: disable=global-statement
    if not enabled():
        return
    _owner_id = await fetch_owner_id()
    if _crashed_at is not None:
        last = int(_crashed_at)
        await alert_owner("owner.restarted", time=f"<t:{last}:F>", ago=f"<t:{last}:R>")
        await announce(online=False)
    await announce(online=True)
    await announce_update()


async def on_clean_stop() -> None:
    """Arrêt demandé (Ctrl+C, docker stop) : messages d'arrêt, puis plus rien à signaler."""
    if not enabled():
        return
    if client.is_ready():
        await announce(online=False)
    clear_heartbeat()


async def on_crash(error: BaseException) -> None:
    """Le bot s'arrête sur une erreur : on prévient tout de suite si Discord répond encore.

    Si l'alerte ne part pas, le signe de vie est gardé : elle partira au redémarrage.
    """
    if not enabled():
        return
    detail = f"{type(error).__name__}: {error}"[:1500]
    try:
        sent = await asyncio.wait_for(
            alert_owner("owner.crashed", detail=detail),
            timeout=OFFLINE_TIMEOUT,
        )
        await asyncio.wait_for(announce(online=False), timeout=OFFLINE_TIMEOUT)
    except (asyncio.TimeoutError, discord.DiscordException, OSError):
        sent = False
    if sent:
        clear_heartbeat()
