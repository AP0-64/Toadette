"""Messages « en ligne » / « se désactive » dans le salon choisi par chaque serveur.

Le message d'arrêt n'est envoyé que pour un arrêt propre (Ctrl+C, docker stop) :
un crash ou une coupure de courant ne laisse pas au bot le temps d'écrire.
"""
import asyncio

import discord

from .polls import resolve_channel
from .settings import all_settings

# Temps maximum pour envoyer les messages d'arrêt (docker stop tue au bout de 10 s)
OFFLINE_TIMEOUT = 8


async def _send(channel_id: int, text: str) -> None:
    """Envoie un message d'état (mentions de rôles autorisées, comme les rappels)."""
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel) or not text.strip():
        return
    try:
        await channel.send(
            text[:2000], allowed_mentions=discord.AllowedMentions(everyone=True, roles=True, users=True)
        )
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le message d'état ({channel_id}) : {e}")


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
