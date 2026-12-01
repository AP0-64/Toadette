"""Événements Discord : démarrage, planning posté, votes."""
import discord

from .client import client
from .config import (
    BOT_CHANNEL_IDS,
    CAN_EMOJI,
    JOIN_LOG_CHANNEL_ID,
    WAR_CHANNELS,
)
from .lobby import sync_lobby
from .polls import (
    get_poll_message,
    hydrate_votes,
    render_embed,
    resolve_channel,
    vote_state,
)
from .scheduler import check_channels, ping_lounge, process_channel
from .state import channel_lock, planning_events, read_channel
from .war import (
    on_war_reaction_add,
    on_war_reaction_remove,
    post_war_polls,
    start_war_loops,
)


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
    """Au démarrage : vide le salon si un planning a été posté pendant que le bot était éteint."""
    for channel_id in BOT_CHANNEL_IDS:
        channel = await resolve_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            continue
        async with channel_lock(channel_id):
            try:
                planning = (await read_channel(channel)).planning
            except discord.HTTPException as e:
                print(f"Impossible de relire le salon {channel_id} : {e}")
                continue
            if planning is not None:
                await clear_previous_messages(planning)


@client.event
async def on_ready() -> None:
    """Démarre les boucles de fond une fois le bot connecté."""
    print("bot Toadette prêt")
    await catch_up_plannings()
    if not check_channels.is_running():
        check_channels.start()
    if not ping_lounge.is_running():
        ping_lounge.start()
    # Sondages du jour manqués pendant que le bot était éteint
    await post_war_polls()
    start_war_loops()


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
    """Bot ajouté sur un serveur : message privé à celui qui l'a ajouté, et annonce dans JOIN_LOG_CHANNEL_ID."""
    adder = await find_adder(guild)
    if adder is not None:
        await send_dm(adder, "Hello world")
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


@client.event
async def on_message(message: discord.Message) -> None:
    """Un nouveau planning vide le salon et remplace le précédent."""
    if message.author == client.user:
        return
    if message.channel.id not in BOT_CHANNEL_IDS:
        return
    if not isinstance(message.channel, discord.TextChannel):
        return

    # Seul un message de planning déclenche quelque chose (un simple "ok" est ignoré)
    if not planning_events(message):
        return

    async with channel_lock(message.channel.id):
        await clear_previous_messages(message)
        # Le planning est relu dans le salon : les events dans moins de 24h ont leur sondage
        try:
            await process_channel(message.channel)
        except discord.HTTPException as e:
            print(f"Erreur HTTP sur le salon {message.channel.id} : {e}")


@client.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent) -> None:
    """Un seul vote par joueur : le nouveau remplace l'ancien."""
    if payload.channel_id in WAR_CHANNELS:
        await on_war_reaction_add(payload)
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
            await sync_lobby(message, user_id, emoji == CAN_EMOJI)


@client.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent) -> None:
    """Retire le vote du joueur et met à jour le sondage et le lobby."""
    if payload.channel_id in WAR_CHANNELS:
        await on_war_reaction_remove(payload)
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
            await sync_lobby(message, payload.user_id, False)
