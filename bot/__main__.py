"""Lancement du bot Toadette : python -m bot"""
import os

from dotenv import load_dotenv

# Import nécessaire : enregistre les handlers sur le client
from . import events  # noqa: F401  # pylint: disable=unused-import
from .client import client
from .settings import init_db


def run() -> None:
    """Lancer le bot Toadette"""
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN_TOADETTE")
    if not token:
        raise RuntimeError(
            "DISCORD_TOKEN_TOADETTE manquant dans le fichier .env "
        )

    init_db()
    client.run(token)


if __name__ == "__main__":
    run()
