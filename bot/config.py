"""Constantes communes à tous les serveurs.

Ce qui se règle par serveur (salons, heures, messages, durées…) est dans
settings.py et se modifie avec /toadette config ou les commandes /toadette.
"""
import os

# Salon du serveur du propriétaire : bot ajouté quelque part, plantage ou arrêt brutal
# https://discord.com/channels/1493980197773643990/1577453121704296539
OWNER_CHANNEL_ID = 1577453121704296539

# Nombre max de messages relus pour retrouver le planning et les sondages du salon
HISTORY_LIMIT = 200

# --- Couleurs des embeds ------------------------------------------------------
TOADETTE_COLOR = 0xF47FFF  # Panneau et aide
SQ_COLOR = 0x2B2D31
WAR_COLOR = 0xE74C3C

# --- Sondages (war et SQ) -----------------------------------------------------
POLL_OPTIONS = [
    ("✅", "Can"),
    ("❕", "Can sub"),
    ("❔", "Not sure"),
    ("❌", "Can't"),
]
CAN_EMOJI = "✅"  # Seuls les Can comptent dans les joueurs manquants et vont dans le lobby
SUB_EMOJI = "❕"
CANT_EMOJI = "❌"
AVAILABLE_EMOJIS = (CAN_EMOJI, SUB_EMOJI)  # Comptent comme dispo (pour les Dropped)
DROPPED = ("✖️", "Dropped")  # Pas un bouton : attribué par le bot


def status_messages_enabled() -> bool:
    """Messages d'allumage / d'arrêt, alertes et annonces de mise à jour actifs ?

    Seulement avec TOADETTE_STATUS_MESSAGES=1 (mis dans compose.yaml : Docker du NAS).
    Lu à chaque fois, car .env est chargé après l'import.
    """
    return os.getenv("TOADETTE_STATUS_MESSAGES", "").strip().lower() in {"1", "true", "yes", "oui"}
