"""Événements Discord : démarrage, ajout sur un serveur, planning posté, votes."""
import discord

from . import commands  # noqa: F401  # pylint: disable=unused-import  (enregistre les commandes)
from .client import client, tree
from .config import CAN_EMOJI, JOIN_LOG_CHANNEL_ID
from .lobby import sync_lobby
from .polls import (
    get_poll_message,
    hydrate_votes,
    render_embed,
    resolve_channel,
    vote_state,
)
from .scheduler import process_channel, start_loops
from .settings import all_settings, get_settings
from .state import channel_lock, planning_events, read_channel
from .status import on_startup
from .war import (
    WarPollView,
    on_war_reaction_add,
    on_war_reaction_remove,
    post_war_polls,
    refresh_copy_buttons,
)

_started = False


async def clear_previous_messages(message: discord.Message) -> None:
    """Supprime tout ce qui précède le message dans le salon, sauf les messages épinglés."""
    channel = message.channel
    if not isinstance(channel, discord.TextChannel):
        return

    try:
        await channel.purge(before=message, limit=None, check=lambda m: not m.pinned)
    except (discord.Forbidden, discord.HTTPException) as e:
        print(f"Impossible de vider le salon : {e}")


async def catch_up_plannings() -> None:
    """Au démarrage : vide le salon SQ si un planning a été posté pendant que le bot était éteint."""
    for settings in all_settings():
        channel_id = settings.sq.channel_id
        if channel_id is None or not settings.sq.clear_on_planning:
            continue
        channel = await resolve_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            continue
        async with channel_lock(channel_id):
            try:
                planning = (await read_channel(channel, settings.sq.planning_authors)).planning
            except discord.HTTPException as e:
                print(f"Impossible de relire le salon {channel_id} : {e}")
                continue
            if planning is not None:
                await clear_previous_messages(planning)


@client.event
async def on_ready() -> None:
    """Une seule fois : message « en ligne », commandes, bouton Copier, rattrapage, boucles de fond."""
    global _started  # pylint: disable=global-statement
    print("bot Toadette prêt")
    if _started:
        return  # Simple reconnexion
    _started = True

    await on_startup()
    client.add_view(WarPollView())
    try:
        await tree.sync()
    except discord.HTTPException as e:
        print(f"Impossible d'enregistrer les commandes : {e}")
    await catch_up_plannings()
    # Sondages de war manqués pendant que le bot était éteint, et boutons des
    # sondages déjà postés remis à jour (nouvelle apparence, anciennes réactions)
    for settings in all_settings():
        await post_war_polls(settings)
        await refresh_copy_buttons(settings)
    start_loops()


# --- Ajout sur un serveur -----------------------------------------------------

WELCOME = """\
👋 **Merci d'avoir ajouté Toadette sur {guild} !**

Toadette organise les events de ton serveur :
- **SQ** : à partir d'un planning, elle poste un sondage de dispo, ouvre un fil privé (lobby) pour ceux qui peuvent jouer, puis nettoie tout après l'event.
- **Wars** : chaque jour, un sondage par horaire de war, des rappels, le nombre de joueurs manquants et un bouton pour copier les noms.
- **Nettoyage** : vide les salons de ton choix chaque jour à l'heure de ton choix.

Pour l'instant elle ne fait rien : tout est désactivé tant que tu n'as pas choisi les salons.
➡️ Sur ton serveur, tape **/toadette config** pour tout régler dans un panneau, ou **/toadette help** pour voir les commandes.

Seuls les membres avec la permission « Gérer le serveur » peuvent changer les réglages.

---

👋 **Thanks for adding Toadette to {guild}!**

Toadette runs your server's events:
- **SQ**: from a schedule, she posts an availability poll, opens a private thread (lobby) for those who can play, then cleans everything up after the event.
- **Wars**: every day, one poll per war time, reminders, how many players are missing and a button to copy the names.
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
    """Un nouveau planning dans le salon SQ vide le salon et remplace le précédent."""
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
        if settings.sq.clear_on_planning:
            await clear_previous_messages(message)
        # Le planning est relu dans le salon : les events assez proches ont leur sondage
        try:
            await process_channel(message.channel, settings)
        except discord.HTTPException as e:
            print(f"Erreur HTTP sur le salon {message.channel.id} : {e}")


# --- Votes --------------------------------------------------------------------

@client.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent) -> None:
    """Un seul vote par joueur : le nouveau remplace l'ancien."""
    if payload.guild_id is None:
        return
    settings = get_settings(payload.guild_id)
    if payload.channel_id == settings.war.channel_id:
        await on_war_reaction_add(payload, settings)
        return
    if payload.channel_id != settings.sq.channel_id:
        return
    message = await get_poll_message(payload)
    if message is None:
        return

    # Sondage pas encore en cache (redémarrage) : les votes sont relus depuis les
    # réactions, qui contiennent déjà celle-ci. Il faut quand même tout répercuter.
    fresh = message.id not in vote_state
    state = await hydrate_votes(message)
    emoji = str(payload.emoji)
    if emoji not in state:
        return

    user_id = payload.user_id
    member = payload.member
    display_name = member.display_name if member else str(payload.user_id)
    changed = fresh
    was_can = user_id in state.get(CAN_EMOJI, {})

    for other_emoji, users in state.items():
        if other_emoji != emoji and user_id in users:
            users.pop(user_id)
            changed = True
            try:
                await message.remove_reaction(
                    other_emoji,
                    discord.Object(id=user_id),
                )
            except discord.HTTPException:
                pass

    if user_id not in state[emoji]:
        state[emoji][user_id] = display_name
        changed = True

    if changed:
        await render_embed(message, state)
        if emoji == CAN_EMOJI or was_can:
            await sync_lobby(message, user_id, emoji == CAN_EMOJI, settings.sq)


@client.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent) -> None:
    """Retire le vote du joueur et met à jour le sondage et le lobby."""
    if payload.guild_id is None:
        return
    settings = get_settings(payload.guild_id)
    if payload.channel_id == settings.war.channel_id:
        await on_war_reaction_remove(payload, settings)
        return
    if payload.channel_id != settings.sq.channel_id:
        return
    message = await get_poll_message(payload)
    if message is None:
        return

    # Même cas qu'à l'ajout : relu après un redémarrage, le vote est déjà absent
    fresh = message.id not in vote_state
    state = await hydrate_votes(message)
    emoji = str(payload.emoji)
    if emoji not in state:
        return
    removed = state[emoji].pop(payload.user_id, None) is not None
    if removed or fresh:
        await render_embed(message, state)
        if emoji == CAN_EMOJI:
            await sync_lobby(message, payload.user_id, False, settings.sq)
