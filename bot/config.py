"""Constantes communes à tous les serveurs.

Ce qui se règle par serveur (salons, heures, messages, durées…) est dans
settings.py et se modifie avec /toadette config ou les commandes /toadette.
"""
import os
import re

# \3 garantit que les deux timestamps (F et R) sont bien identiques
POLL_LINE_PATTERN = re.compile(r"`#(\d+)` \*\*(.*?):\*\* <t:(\d+):F> - <t:\3:R>")

POLL_OPTIONS = [
    ("✅", "Can"),
    ("❓", "Not sure"),
    ("❌", "Can't"),
]
CAN_EMOJI = "✅"
SQ_COLOR = 0x2B2D31

# Nombre max de messages relus pour retrouver le planning et les sondages du salon
HISTORY_LIMIT = 200

# Salon (serveur du propriétaire) prévenu quand le bot est ajouté sur un serveur
# https://discord.com/channels/1493980197773643990/1577453121704296539
JOIN_LOG_CHANNEL_ID = 1577453121704296539
def status_messages_enabled() -> bool:
    """Messages d'allumage / d'arrêt, alertes et annonces de mise à jour actifs ?

    Seulement avec TOADETTE_STATUS_MESSAGES=1 (mis dans compose.yaml : Docker du NAS).
    Lu à chaque fois, car .env est chargé après l'import.
    """
    return os.getenv("TOADETTE_STATUS_MESSAGES", "").strip().lower() in {"1", "true", "yes", "oui"}


# Salon (serveur du propriétaire) alerté quand le bot plante ou s'est arrêté brutalement
ALERT_CHANNEL_ID = 1577453121704296539

# --- Wars ---------------------------------------------------------------------
WAR_COLOR = 0xE74C3C
WAR_OPTIONS = [
    ("✅", "Can"),
    ("❕", "Can sub"),
    ("❔", "Not sure"),
    ("❌", "Can't"),
]
WAR_CAN_EMOJIS = ("✅", "❕")  # Comptent comme dispo (pour les Dropped)
WAR_PLAYER_EMOJI = "✅"  # Seuls les Can comptent dans les joueurs manquants
WAR_CANT_EMOJI = "❌"
WAR_DROPPED = ("✖️", "Dropped")  # Pas une réaction : attribué par le bot
