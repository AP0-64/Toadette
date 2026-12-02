"""Lancement du bot Toadette : python -m bot"""
import asyncio
import os
import signal

import discord
from dotenv import load_dotenv

# Import nécessaire : enregistre les handlers sur le client
from . import events  # noqa: F401  # pylint: disable=unused-import
from .client import client
from .settings import init_db
from .status import heartbeat_loop, on_clean_stop, on_crash, read_previous_run


async def start(token: str) -> None:
    """Lance le client et l'arrête proprement sur Ctrl+C ou docker stop (SIGINT / SIGTERM).

    Avant de se déconnecter, le bot annonce qu'il se désactive dans les salons
    d'état. Un deuxième signal pendant l'arrêt coupe tout de suite. Si le client
    s'arrête sur une erreur, le propriétaire est alerté avant que l'erreur remonte.
    """
    stop = asyncio.Event()

    def on_signal() -> None:
        if stop.is_set():
            os._exit(1)  # Arrêt bloqué : on force
        print("Arrêt demandé…")
        stop.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, on_signal)
        except NotImplementedError:
            pass  # Windows : Ctrl+C coupe sans message

    heartbeat = asyncio.create_task(heartbeat_loop())
    async with client:
        runner = asyncio.create_task(client.start(token))
        stopper = asyncio.create_task(stop.wait())
        await asyncio.wait({runner, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if not stop.is_set():
            stopper.cancel()
            heartbeat.cancel()
            error = runner.exception()
            if error is not None:
                await on_crash(error)  # Avant que la connexion HTTP soit fermée
                raise error
            await on_clean_stop()  # Client fermé sans erreur
            return
        heartbeat.cancel()
        await on_clean_stop()
        await client.close()
        await runner


def run() -> None:
    """Lancer le bot Toadette"""
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN_TOADETTE")
    if not token:
        raise RuntimeError(
            "DISCORD_TOKEN_TOADETTE manquant dans le fichier .env "
        )

    init_db()
    read_previous_run()  # Avant d'écrire le nouveau signe de vie
    discord.utils.setup_logging()  # Mêmes logs que client.run()
    asyncio.run(start(token))
    print("Bot arrêté")


if __name__ == "__main__":
    run()
