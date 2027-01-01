"""Événements Discord : démarrage, ajout sur un serveur, planning posté."""
import discord

from . import commands  # noqa: F401  # pylint: disable=unused-import  (enregistre les commandes)
from .client import client, text_channel, tree
from .config import owner_channel_id
from .i18n import CommandTranslator, language_name, t
from .owner import register_owner_commands
from .polls import PollButtons
from .scheduler import start_loops
from .settings import all_settings, get_settings
from .sq import post_sq_polls, process_channel
from .state import channel_lock, planning_events
from .status import on_startup
from .text import guild_language
from .war import post_war_polls

_started = False


@client.event
async def on_ready() -> None:
    """Une seule fois : message « en ligne », boutons des sondages, commandes, rattrapage, boucles de fond."""
    global _started  # pylint: disable=global-statement
    print("bot Toadette prêt")
    if _started:
        return  # Simple reconnexion
    _started = True

    await on_startup()
    client.add_view(PollButtons())
    await tree.set_translator(CommandTranslator())  # Avant sync : noms et descriptions dans chaque langue
    try:
        await tree.sync()
    except discord.HTTPException as e:
        print(f"Impossible d'enregistrer les commandes : {e}")
    await register_owner_commands()
    # Sondages manqués pendant que le bot était éteint, et boutons des sondages déjà postés remis à jour
    for settings in all_settings():
        await post_war_polls(settings)
        await post_sq_polls(settings)
    start_loops()


# --- Ajout sur un serveur -----------------------------------------------------

async def find_adder(guild: discord.Guild) -> discord.User | discord.Member | None:
    """Qui a ajouté le bot, lu dans le journal d'audit (None sans la permission)."""
    try:
        async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.bot_add):
            if client.user and entry.target and entry.target.id == client.user.id:
                return entry.user
    except discord.HTTPException as e:
        print(f"Journal d'audit illisible sur {guild.name} : {e}")
    return None


async def send_dm(user: discord.User | discord.Member, content: str) -> None:
    """Message privé (ignoré si l'utilisateur les refuse)."""
    try:
        await user.send(content)
    except discord.HTTPException as e:
        print(f"Impossible d'écrire en privé à {user.name} : {e}")


@client.event
async def on_guild_join(guild: discord.Guild) -> None:
    """Bot ajouté : présentation en privé à celui qui l'a ajouté, et annonce au propriétaire."""
    adder = await find_adder(guild)
    if adder is not None:
        # Un message privé n'a pas de langue connue : celle du serveur
        language = guild_language(get_settings(guild.id))
        await send_dm(adder, t(language, "welcome", guild=guild.name, language=language_name(language)))
    channel = await text_channel(owner_channel_id())
    if channel is None:
        return
    language = guild_language(get_settings(channel.guild.id))
    if adder is not None:
        text = t(language, "owner.added", who=f"{adder.display_name} (@{adder.name})", guild=guild.name)
    else:
        text = t(language, "owner.added_unknown", guild=guild.name)
    try:
        # Aucune mention : un nom de serveur « @everyone » ne pinguera personne
        await channel.send(
            text,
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
    channel = message.channel
    if channel.id != settings.sq.channel_id or not isinstance(channel, discord.TextChannel):
        return

    # Seul un message de planning déclenche quelque chose (un simple "ok" est ignoré)
    if not planning_events(message, settings.sq.planning_authors):
        return

    async with channel_lock(channel.id):
        # Le planning est relu dans le salon : les SQ du jour ont leur sondage tout de suite
        try:
            await process_channel(channel, settings)
        except discord.HTTPException as e:
            print(f"Erreur HTTP sur le salon {channel.id} : {e}")
