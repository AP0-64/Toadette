"""Événements Discord : démarrage, ajout sur un serveur, planning posté, anciennes réactions."""
import discord

from . import commands  # noqa: F401  # pylint: disable=unused-import  (enregistre les commandes)
from .client import client, resolve_channel, tree
from .config import JOIN_LOG_CHANNEL_ID
from .polls import PollView
from .scheduler import start_loops
from .settings import all_settings, get_settings
from .sq import post_sq_polls, process_channel
from .state import channel_lock, planning_events
from .status import on_startup
from .war import (
    on_war_reaction_add,
    on_war_reaction_remove,
    post_war_polls,
    refresh_copy_buttons,
)

_started = False


@client.event
async def on_ready() -> None:
    """Une seule fois : message « en ligne », commandes, bouton Copier, rattrapage, boucles de fond."""
    global _started  # pylint: disable=global-statement
    print("bot Toadette prêt")
    if _started:
        return  # Simple reconnexion
    _started = True

    await on_startup()
    client.add_view(PollView())
    try:
        await tree.sync()
    except discord.HTTPException as e:
        print(f"Impossible d'enregistrer les commandes : {e}")
    # Sondages manqués pendant que le bot était éteint, et boutons des
    # sondages déjà postés remis à jour (nouvelle apparence, anciennes réactions)
    for settings in all_settings():
        await post_war_polls(settings)
        await refresh_copy_buttons(settings)
        await post_sq_polls(settings)
    start_loops()


# --- Ajout sur un serveur -----------------------------------------------------

WELCOME = """\
👋 **Merci d'avoir ajouté Toadette sur {guild} !**

Toadette organise les events de ton serveur :
- **SQ** : à partir d'un planning, elle poste chaque jour les sondages de dispo, ouvre un fil privé (lobby) pour ceux qui peuvent jouer, puis vide le salon chaque jour.
- **Wars** : chaque jour, un sondage par horaire de war, des rappels, le nombre de joueurs manquants et un bouton pour copier les noms.
- **Rappels** : des messages de ton choix, à la date de ton choix, répétés ou non.
- **Nettoyage** : vide les salons de ton choix chaque jour à l'heure de ton choix.

Pour l'instant elle ne fait rien : tout est désactivé tant que tu n'as pas choisi les salons.
➡️ Sur ton serveur, tape **/toadette config** pour tout régler dans un panneau, ou **/toadette help** pour voir les commandes.

Seuls les membres avec la permission « Gérer le serveur » peuvent changer les réglages.

---

👋 **Thanks for adding Toadette to {guild}!**

Toadette runs your server's events:
- **SQ**: from a schedule, she posts the day's availability polls, opens a private thread (lobby) for those who can play, then empties the channel every day.
- **Wars**: every day, one poll per war time, reminders, how many players are missing and a button to copy the names.
- **Reminders**: any message, at any date, repeated or not.
- **Cleanup**: empties the channels you choose every day at the time you choose.

For now she does nothing: everything stays off until you pick the channels.
➡️ On your server, type **/toadette config** to set everything up in a panel, or **/toadette help** to see the commands.

Only members with the "Manage Server" permission can change the settings.
"""


async def find_adder(guild: discord.Guild) -> discord.User | discord.Member | None:
    """Qui a ajouté le bot, lu dans le journal d'audit (None sans la permission)."""
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.bot_add):
            if client.user and entry.target and entry.target.id == client.user.id:
                return entry.user
    except discord.HTTPException as e:
        print(f"Journal d'audit illisible sur {guild.name} : {e}")
    return None


async def send_dm(user: discord.abc.User, content: str) -> None:
    """Message privé (ignoré si l'utilisateur les refuse)."""
    try:
        await user.send(content)
    except discord.HTTPException as e:
        print(f"Impossible d'écrire en privé à {user.name} : {e}")


@client.event
async def on_guild_join(guild: discord.Guild) -> None:
    """Bot ajouté : présentation en privé à celui qui l'a ajouté, et annonce dans JOIN_LOG_CHANNEL_ID."""
    adder = await find_adder(guild)
    if adder is not None:
        await send_dm(adder, WELCOME.format(guild=guild.name))
    who = f"{adder.display_name} (@{adder.name})" if adder else "Quelqu'un"
    channel = await resolve_channel(JOIN_LOG_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        return
    try:
        # Aucune mention : un nom de serveur « @everyone » ne pinguera personne
        await channel.send(
            f"{who} a ajouté Toadette sur le serveur {guild.name}",
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException as e:
        print(f"Impossible d'annoncer l'ajout sur {guild.name} : {e}")


# --- Planning SQ --------------------------------------------------------------

@client.event
async def on_message(message: discord.Message) -> None:
    """Un nouveau planning dans le salon SQ remplace le précédent."""
    if message.author == client.user or message.guild is None:
        return
    settings = get_settings(message.guild.id)
    if message.channel.id != settings.sq.channel_id:
        return
    if not isinstance(message.channel, discord.TextChannel):
        return

    # Seul un message de planning déclenche quelque chose (un simple "ok" est ignoré)
    if not planning_events(message, settings.sq.planning_authors):
        return

    async with channel_lock(message.channel.id):
        # Le planning est relu dans le salon : les SQ du jour ont leur sondage tout de suite
        try:
            await process_channel(message.channel, settings)
        except discord.HTTPException as e:
            print(f"Erreur HTTP sur le salon {message.channel.id} : {e}")


# --- Anciens sondages de war à réactions ----------------------------------------

@client.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent) -> None:
    """Vote par réaction (les nouveaux sondages ont des boutons)."""
    if payload.guild_id is None:
        return
    settings = get_settings(payload.guild_id)
    if payload.channel_id == settings.war.channel_id:
        await on_war_reaction_add(payload, settings)


@client.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent) -> None:
    """Réaction retirée d'un ancien sondage de war."""
    if payload.guild_id is None:
        return
    settings = get_settings(payload.guild_id)
    if payload.channel_id == settings.war.channel_id:
        await on_war_reaction_remove(payload, settings)
