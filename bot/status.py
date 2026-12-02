"""Messages d'allumage et d'arrêt, et alerte au propriétaire après un arrêt brutal.

- Arrêt propre (Ctrl+C, docker stop) : chaque serveur reçoit son message d'arrêt.
- Erreur Python qui arrête le bot : messages d'arrêt et alerte envoyés tout de suite,
  si Discord répond encore.
- kill -9, coupure de courant, NAS planté : le bot ne peut rien écrire sur le moment.
  Il écrit un signe de vie chaque minute dans data/heartbeat, effacé à l'arrêt propre.
  S'il le retrouve en démarrant, l'arrêt était brutal : il envoie alors (en retard)
  les messages d'arrêt et une alerte dans ALERT_CHANNEL_ID.

Tout cela n'est actif que si TOADETTE_STATUS_MESSAGES=1 (mis dans compose.yaml, donc
seulement pour le Docker du NAS) : un lancement en local n'envoie rien à personne.
"""
import asyncio
import os
import time

import discord

from .client import client
from .config import ALERT_CHANNEL_ID
from .polls import resolve_channel
from .settings import DB_PATH, all_settings

# Temps maximum pour envoyer les messages d'arrêt (docker stop tue au bout de 10 s)
OFFLINE_TIMEOUT = 8
HEARTBEAT_PATH = DB_PATH.parent / "heartbeat"
HEARTBEAT_EVERY = 60  # secondes

_mentions = discord.AllowedMentions(everyone=True, roles=True, users=True)
# Dernier signe de vie du lancement précédent (None : il s'était arrêté proprement)
_crashed_at: float | None = None
# Propriétaire du bot, pingé dans les alertes (lu au démarrage)
_owner_id: int | None = None


# --- Signe de vie -------------------------------------------------------------

def enabled() -> bool:
    """Messages d'état et alertes actifs ? (lu à chaque fois : .env est chargé après l'import)"""
    return os.getenv("TOADETTE_STATUS_MESSAGES", "").strip().lower() in {"1", "true", "yes", "oui"}


def read_previous_run() -> None:
    """Au lancement, avant tout : le lancement précédent s'est-il arrêté brutalement ?"""
    global _crashed_at  # pylint: disable=global-statement
    if not enabled():
        print("Messages d'allumage / d'arrêt désactivés (TOADETTE_STATUS_MESSAGES absent)")
        return
    try:
        _crashed_at = float(HEARTBEAT_PATH.read_text(encoding="utf-8").strip())
    except FileNotFoundError:
        _crashed_at = None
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

async def _send(channel_id: int, text: str) -> bool:
    """Envoie un message d'état. True si envoyé."""
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel) or not text.strip():
        return False
    try:
        await channel.send(text[:2000], allowed_mentions=_mentions)
        return True
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le message d'état ({channel_id}) : {e}")
        return False


async def announce(online: bool) -> None:
    """Prévient chaque serveur qui a choisi un salon d'état."""
    jobs = [
        _send(s.status.channel_id, s.status.online_text if online else s.status.offline_text)
        for s in all_settings()
        if s.status.channel_id is not None
    ]
    if not jobs:
        return
    try:
        await asyncio.wait_for(asyncio.gather(*jobs), timeout=None if online else OFFLINE_TIMEOUT)
    except asyncio.TimeoutError:
        print("Messages d'arrêt pas tous envoyés à temps")


async def alert_owner(text: str) -> bool:
    """Alerte dans le salon du propriétaire, avec un ping pour être notifié. True si envoyée."""
    ping = f"<@{_owner_id}> " if _owner_id else ""
    return await _send(ALERT_CHANNEL_ID, f"{ping}{text}")


async def _find_owner() -> None:
    """Propriétaire du bot (ou de l'équipe qui le possède), pour le pinger dans les alertes."""
    global _owner_id  # pylint: disable=global-statement
    try:
        info = await client.application_info()
    except discord.HTTPException:
        return
    owner = info.team.owner if info.team and info.team.owner else info.owner
    _owner_id = owner.id if owner else None


# --- Démarrage et arrêts ------------------------------------------------------

async def on_startup() -> None:
    """Au premier on_ready : après un arrêt brutal, alerte et messages d'arrêt en retard."""
    if not enabled():
        return
    await _find_owner()
    if _crashed_at is not None:
        last = int(_crashed_at)
        await alert_owner(
            "🚨 **Toadette s'est arrêté brutalement** (crash, kill -9, coupure de courant ou NAS "
            f"planté) et vient de redémarrer.\nDernier signe de vie : <t:{last}:F> (<t:{last}:R>)."
        )
        await announce(online=False)
    await announce(online=True)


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
            alert_owner(f"🚨 **Toadette a planté et s'arrête.**\n```\n{detail}\n```"),
            timeout=OFFLINE_TIMEOUT,
        )
        await asyncio.wait_for(announce(online=False), timeout=OFFLINE_TIMEOUT)
    except (asyncio.TimeoutError, discord.DiscordException, OSError):
        sent = False
    if sent:
        clear_heartbeat()
