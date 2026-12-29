"""Constantes communes à tous les serveurs.

Ce qui se règle par serveur (salons, heures, messages, durées…) est dans
settings.py et se modifie avec /toadette config ou les commandes /toadette.
Ce qui est privé (token, salon du propriétaire) est dans .env, jamais publié.
"""
import os

# Nombre max de messages relus pour retrouver le planning et les sondages du salon
HISTORY_LIMIT = 200

# --- Couleurs des embeds ------------------------------------------------------
TOADETTE_COLOR = 0xF47FFF  # Panneau et aide
SQ_COLOR = 0x2B2D31
WAR_COLOR = 0xE74C3C

# --- Sondages (war et SQ) -----------------------------------------------------
POLL_OPTIONS = [
    ("✅", "vote.can"),
    ("❕", "vote.sub"),
    ("❔", "vote.maybe"),
    ("❌", "vote.cant"),
]  # (emoji, clé du nom dans les fichiers de langue)
CAN_EMOJI = "✅"  # Seuls les Can comptent dans les joueurs manquants et vont dans le lobby
SUB_EMOJI = "❕"
CANT_EMOJI = "❌"
AVAILABLE_EMOJIS = (CAN_EMOJI, SUB_EMOJI)  # Comptent comme dispo (pour les Dropped)
DROPPED = ("✖️", "vote.dropped")  # Pas un bouton : attribué par le bot


def status_messages_enabled() -> bool:
    """Messages d'allumage / d'arrêt, alertes et annonces de mise à jour actifs ?

    Seulement avec TOADETTE_STATUS_MESSAGES=1 (mis dans compose.yaml : Docker du NAS).
    Lu à chaque fois, car .env est chargé après l'import.
    """
    return os.getenv("TOADETTE_STATUS_MESSAGES", "").strip().lower() in {"1", "true", "yes", "oui"}


def owner_channel_id() -> int | None:
    """Salon privé du propriétaire : bot ajouté quelque part, plantage ou arrêt brutal.

    TOADETTE_OWNER_CHANNEL dans .env. None s'il est absent : personne n'est prévenu.
    """
    value = os.getenv("TOADETTE_OWNER_CHANNEL", "").strip()
    return int(value) if value.isdecimal() else None
