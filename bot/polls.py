"""Sondages à boutons, communs aux wars et aux SQ : votes, drops, bouton Copier.

On vote avec les boutons sous le sondage : les votes sont gardés dans la base (table
war_votes), puisque Discord ne les garde pas. Les anciens sondages votés par
réactions restent lus depuis leurs réactions.

Chaque type de sondage a ses réglages (PollSettings) : ❕ Can sub, ✖️ Dropped et le
bouton Copier s'activent séparément pour les wars et pour les SQ.

Drop : un ✅/❕ qui passe à ❌ peu avant l'event (drop_window) devient ✖️ Dropped. Si le
staff a choisi un salon des drops, une popup demande d'abord la raison (obligatoire),
et le drop n'est fait qu'une fois la popup validée ; la raison part dans ce salon.
"""
import datetime
import re
import time
from dataclasses import dataclass

import discord

from .client import client, resolve_channel
from .config import (
    AVAILABLE_EMOJIS,
    CAN_EMOJI,
    CANT_EMOJI,
    DROPPED,
    POLL_OPTIONS,
    SUB_EMOJI,
    WAR_COLOR,
)
from .lobby import sync_lobby
from .settings import GuildSettings, PollSettings, database, get_settings
from .state import Event, channel_lock, poll_event
from .text import tr, ui_language
from .timeutil import format_duration

WAR_TIME_PATTERN = re.compile(r"<t:(\d+):F>")
DROPPED_EMOJI, DROPPED_LABEL = DROPPED
VOTE_EMOJIS = [emoji for emoji, _ in POLL_OPTIONS]
# Bouton de vote -> catégorie (les custom_id ne changent jamais : boutons persistants)
VOTE_BUTTONS = {"can": "✅", "sub": "❕", "maybe": "❔", "cant": "❌"}
COPY_ID = "war:copy_names"
OLD_EMOJIS = {"❓": "❔"}  # Réactions des anciens sondages SQ -> catégorie
VOTES_KEPT_DAYS = 7  # Votes plus vieux effacés de la base
# Couleur du message au staff quand un Dropped change son vote.
# 0x010101 et pas 0x000000 : Discord n'affiche pas de barre pour la couleur 0.
UNDROP_COLORS = {"✅": 0x2ECC71, "❕": 0xFFFFFF, "❔": 0x010101}

# message_id -> catégorie (emoji, dont ✖️ Dropped) -> {user_id: display_name}
Votes = dict[str, dict[int, str]]
_votes: dict[int, Votes] = {}


# --- Sondages -----------------------------------------------------------------

@dataclass
class Poll:
    """Ce qu'on sait d'un sondage en lisant son message."""
    options: PollSettings  # Réglages war ou SQ du serveur
    timestamp: int  # Heure de la war ou de l'event
    event: Event | None  # Event SQ, None pour une war


def war_timestamp(message: discord.Message) -> int | None:
    """Heure d'une war si le message est un de nos sondages de war, sinon None."""
    if message.author != client.user or not message.embeds:
        return None
    if message.embeds[0].fields or poll_event(message) is not None:
        return None  # Message de drop (il a un champ), ou sondage SQ
    match = WAR_TIME_PATTERN.search(message.embeds[0].description or "")
    return int(match.group(1)) if match else None


def read_poll(message: discord.Message, settings: GuildSettings) -> Poll | None:
    """Sondage de war ou de SQ (None si le message n'en est pas un)."""
    event = poll_event(message)
    if event is not None:
        return Poll(settings.sq, event.timestamp, event)
    timestamp = war_timestamp(message)
    return Poll(settings.war, timestamp, None) if timestamp is not None else None


def build_description(timestamp: int, options: PollSettings, votes: Votes | None = None) -> str:
    """Horaire (converti à l'heure de chaque membre) puis votants par catégorie.

    Une catégorie désactivée reste affichée si des joueurs y sont déjà : personne ne disparaît.
    """
    parts = [f"<t:{timestamp}:F> - <t:{timestamp}:R>"]
    for emoji, label in [*POLL_OPTIONS, DROPPED]:
        users = list((votes or {}).get(emoji, {}).values())
        if votes is None and emoji != DROPPED_EMOJI and (emoji != SUB_EMOJI or options.sub):
            parts.append(f"{emoji} **{label} (0)**")
        elif users:
            parts.append(f"{emoji} **{label} ({len(users)})**\n" + ", ".join(users))
    return "\n\n".join(parts)


def empty_votes() -> Votes:
    """Aucun vote, Dropped compris."""
    return {emoji: {} for emoji in [*VOTE_EMOJIS, DROPPED_EMOJI]}


async def send_poll(
    channel: discord.TextChannel, options: PollSettings, title: str, timestamp: int, color: int
) -> discord.Message:
    """Poste un sondage vide, avec ses boutons de vote."""
    embed = discord.Embed(title=title, description=build_description(timestamp, options), color=color)
    message = await channel.send(embed=embed, view=poll_view(options))
    _votes[message.id] = empty_votes()
    return message


async def empty_channel(channel: discord.TextChannel) -> None:
    """Vide le salon, sauf les messages épinglés. À appeler avec channel_lock(channel.id)."""
    try:
        deleted = await channel.purge(limit=None, check=lambda m: not m.pinned)
    except discord.HTTPException as e:
        print(f"Impossible de vider le salon {channel.id} : {e}")
        return
    forget_votes([message.id for message in deleted])


# --- Votes : lecture et enregistrement ----------------------------------------

def dropped_names(message: discord.Message) -> set[str]:
    """Noms affichés dans la catégorie Dropped de l'embed."""
    description = message.embeds[0].description or ""
    for part in description.split("\n\n"):
        if part.startswith(DROPPED_EMOJI) and "\n" in part:
            return set(part.split("\n", 1)[1].split(", "))
    return set()


def load_votes(message_id: int) -> Votes | None:
    """Votes enregistrés dans la base (None si aucun)."""
    rows = database().execute(
        "SELECT user_id, emoji, name FROM war_votes WHERE message_id = ?", (message_id,)
    ).fetchall()
    if not rows:
        return None
    votes = empty_votes()
    for user_id, emoji, name in rows:
        votes.setdefault(emoji, {})[user_id] = name
    return votes


def save_votes(message_id: int, votes: Votes) -> None:
    """Enregistre les votes du sondage (remplace les précédents)."""
    db = database()
    db.execute("DELETE FROM war_votes WHERE message_id = ?", (message_id,))
    db.executemany(
        "INSERT INTO war_votes (message_id, user_id, emoji, name) VALUES (?, ?, ?, ?)",
        [(message_id, uid, emoji, name) for emoji, users in votes.items() for uid, name in users.items()],
    )
    db.commit()


def forget_votes(message_ids: list[int]) -> None:
    """Oublie les votes de sondages supprimés, et ceux de plus de VOTES_KEPT_DAYS jours."""
    for message_id in message_ids:
        _votes.pop(message_id, None)
    oldest = discord.utils.time_snowflake(
        discord.utils.utcnow() - datetime.timedelta(days=VOTES_KEPT_DAYS)
    )
    db = database()
    db.executemany("DELETE FROM war_votes WHERE message_id = ?", [(m,) for m in message_ids])
    db.execute("DELETE FROM war_votes WHERE message_id < ?", (oldest,))
    db.commit()


async def hydrate_votes(message: discord.Message) -> Votes:
    """Votes du sondage : en mémoire, sinon dans la base, sinon relus depuis les réactions.

    Les réactions ne servent qu'aux anciens sondages. Dropped n'y est pas une
    réaction : ce sont des ❌ déjà affichés en Dropped.
    """
    if message.id in _votes:
        return _votes[message.id]
    votes = load_votes(message.id)
    if votes is None:
        votes = empty_votes()
        for reaction in message.reactions:
            emoji = OLD_EMOJIS.get(str(reaction.emoji), str(reaction.emoji))
            if emoji in VOTE_EMOJIS:
                async for user in reaction.users():
                    if client.user and user.id != client.user.id:
                        votes[emoji][user.id] = user.display_name
        dropped = dropped_names(message)
        for user_id, name in list(votes[CANT_EMOJI].items()):
            if name in dropped:
                votes[DROPPED_EMOJI][user_id] = votes[CANT_EMOJI].pop(user_id)
    _votes[message.id] = votes
    return votes


def _look(custom_id: str | None, label: str | None, style: discord.ButtonStyle) -> tuple:
    return (custom_id, label or None, int(style.value))


def buttons_outdated(message: discord.Message, options: PollSettings) -> bool:
    """Les boutons du sondage ne correspondent plus (réglages, apparence, ancien sondage) ?"""
    current = [
        _look(child.custom_id, getattr(child, "label", None), child.style)
        for row in message.components
        for child in getattr(row, "children", [])
        if getattr(child, "custom_id", None) and getattr(child, "style", None) is not None
    ]
    expected = [
        _look(item.custom_id, item.label, item.style)
        for item in poll_view(options).children
        if isinstance(item, discord.ui.Button)
    ]
    return current != expected


async def render_poll(message: discord.Message, poll: Poll, votes: Votes) -> None:
    """Enregistre les votes et met à jour le sondage (embed, boutons) s'il a changé."""
    save_votes(message.id, votes)
    embed = message.embeds[0]
    description = build_description(poll.timestamp, poll.options, votes)
    if description != embed.description or buttons_outdated(message, poll.options):
        await message.edit(
            embed=discord.Embed(title=embed.title, description=description, color=embed.color),
            view=poll_view(poll.options),
        )
    await drop_old_reactions(message)


async def refresh_buttons(message: discord.Message, settings: GuildSettings) -> None:
    """Remet à jour les boutons d'un sondage déjà posté (réglages changés, ancien sondage à réactions)."""
    poll = read_poll(message, settings)
    if poll is not None and buttons_outdated(message, poll.options):
        await render_poll(message, poll, await hydrate_votes(message))


async def drop_old_reactions(message: discord.Message) -> None:
    """Ancien sondage passé aux boutons : retire ses réactions (votes déjà enregistrés avant)."""
    if not message.reactions:
        return
    try:
        await message.clear_reactions()
    except discord.HTTPException as e:
        print(f"Impossible de retirer les anciennes réactions du sondage {message.id} : {e}")


def is_late(poll: Poll) -> bool:
    """Assez près de l'event pour qu'un ✅/❕ -> ❌ soit un drop ? (jamais si Dropped est désactivé)"""
    return poll.options.dropped and time.time() >= poll.timestamp - poll.options.drop_window * 60


def apply_vote(votes: Votes, user_id: int, name: str, emoji: str, late: bool) -> None:
    """Un seul vote par joueur. ✅/❕ -> ❌ tardif (ou ❌ tardif d'un Dropped) : Dropped."""
    was_in = any(user_id in votes[e] for e in AVAILABLE_EMOJIS)
    was_dropped = user_id in votes[DROPPED_EMOJI]
    for category in votes.values():
        category.pop(user_id, None)
    if emoji == CANT_EMOJI and late and (was_dropped or was_in):
        votes[DROPPED_EMOJI][user_id] = name
    else:
        votes[emoji][user_id] = name


def current_vote(votes: Votes, user_id: int) -> str | None:
    """Catégorie du joueur (Dropped compris), ou None."""
    return next((emoji for emoji, users in votes.items() if user_id in users), None)


# --- Votes : boutons ----------------------------------------------------------

def poll_view(options: PollSettings) -> "PollView":
    """Boutons du sondage selon les réglages."""
    return PollView(options.language, copy=options.copy_button, sub=options.sub)


class PollView(discord.ui.View):
    """Boutons sous les sondages : vote, et Copier. Persistants : marchent après un redémarrage."""

    def __init__(self, language: str = "fr", copy: bool = True, sub: bool = True) -> None:
        super().__init__(timeout=None)
        for key, emoji in VOTE_BUTTONS.items():
            if emoji == SUB_EMOJI and not sub:
                continue
            self.add_item(VoteButton(key, emoji))
        if copy:
            self.add_item(CopyButton(tr(language, "Copier", "Copy")))


# Couleur de chaque bouton de vote. Discord n'a que bleu, gris, vert et rouge (pas de blanc) :
# ❕ (blanc) ressort sur le bleu, ❌ (rouge) sur le gris.
VOTE_STYLES = {
    "✅": discord.ButtonStyle.secondary,
    "❕": discord.ButtonStyle.secondary,
    "❔": discord.ButtonStyle.secondary,
    "❌": discord.ButtonStyle.secondary,
}


class VoteButton(discord.ui.Button):
    """Un bouton de vote : l'emoji seul, pour des boutons étroits (les noms sont dans le sondage)."""

    def __init__(self, key: str, emoji: str) -> None:
        super().__init__(emoji=emoji, style=VOTE_STYLES[emoji], custom_id=f"war:vote:{key}", row=0)
        self.vote = emoji

    async def callback(self, interaction: discord.Interaction) -> None:
        await on_vote_button(interaction, self.vote)


class CopyButton(discord.ui.Button):
    """Bouton Copier : les noms en texte simple, visibles seulement par celui qui clique."""

    def __init__(self, label: str) -> None:
        # Sur la même ligne que les votes : une seule rangée, à peu près de la largeur du sondage
        super().__init__(label=label, style=discord.ButtonStyle.secondary, custom_id=COPY_ID, row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        await send_names(interaction)


async def on_vote_button(interaction: discord.Interaction, emoji: str) -> None:
    """Vote d'un joueur. Un ✅/❕ -> ❌ tardif ouvre d'abord la popup de drop (si un salon est réglé)."""
    message, channel = interaction.message, interaction.channel
    if message is None or interaction.guild_id is None or not isinstance(channel, discord.TextChannel):
        return
    poll = read_poll(message, get_settings(interaction.guild_id))
    if poll is None:
        return
    options, user = poll.options, interaction.user

    async with channel_lock(channel.id):
        votes = await hydrate_votes(message)
        previous = current_vote(votes, user.id)
        late = is_late(poll)
        if (
            previous == emoji
            or (emoji == SUB_EMOJI and not options.sub)  # Bouton retiré entre-temps
            or (emoji == CANT_EMOJI and previous == DROPPED_EMOJI and options.dropped)
        ):
            # Un vote se change mais ne se retire pas : recliquer dessus ne fait rien
            # (et un Dropped qui reclique ❌ reste Dropped, visible pour le staff)
            await interaction.response.defer()
            return
        if (
            emoji == CANT_EMOJI
            and previous in AVAILABLE_EMOJIS
            and late
            and options.drop_channel_id is not None
        ):
            # Drop : rien ne change tant que la raison n'est pas donnée et validée
            # Popup dans la langue du Discord de la personne
            await interaction.response.send_modal(DropModal(ui_language(interaction), message.id))
            return
        apply_vote(votes, user.id, user.display_name, emoji, late)
        save_votes(message.id, votes)
        await interaction.response.edit_message(
            embed=discord.Embed(
                title=message.embeds[0].title,
                description=build_description(poll.timestamp, options, votes),
                color=message.embeds[0].color,
            ),
            view=poll_view(options),
        )
        await drop_old_reactions(message)
    await after_vote(poll, message, user.id, user.display_name, previous, emoji)


async def after_vote(
    poll: Poll, message: discord.Message, user_id: int, name: str, previous: str | None, new: str
) -> None:
    """Suites d'un changement de vote : staff prévenu si un Dropped revient, lobby SQ mis à jour."""
    if previous == DROPPED_EMOJI and new in UNDROP_COLORS:
        await send_undrop_log(poll, user_id, name, message, new)
    if poll.event is not None and (previous == CAN_EMOJI) != (new == CAN_EMOJI):
        await sync_lobby(message, poll.event, user_id, new == CAN_EMOJI, poll.options.language)


class DropModal(discord.ui.Modal):
    """Popup de drop : la raison est obligatoire. Fermer la popup ne change rien."""

    def __init__(self, language: str, message_id: int) -> None:
        super().__init__(title=tr(language, "Confirmer ton drop", "Confirm your drop"))
        self.language = language
        self.message_id = message_id
        self.reason = discord.ui.TextInput(
            label=tr(language, "Pourquoi tu drop ?", "Why are you dropping?"),
            style=discord.TextStyle.paragraph,
            placeholder=tr(language, "Ta raison (obligatoire)", "Your reason (required)"),
            required=True,
            max_length=500,
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await confirm_drop(interaction, self.language, self.message_id, self.reason.value)


async def confirm_drop(
    interaction: discord.Interaction, language: str, message_id: int, reason: str
) -> None:
    """Popup validée : Dropped si la raison n'est pas vide, puis message au staff."""
    reason = reason.strip()
    if not reason:
        await interaction.response.send_message(
            tr(
                language,
                "⚠️ Il faut une raison pour drop. Ton vote n'a pas changé.",
                "⚠️ A reason is required to drop. Your vote hasn't changed.",
            ),
            ephemeral=True,
        )
        return
    channel = interaction.channel
    if interaction.guild_id is None or not isinstance(channel, discord.TextChannel):
        return
    user = interaction.user
    async with channel_lock(channel.id):
        try:
            message = await channel.fetch_message(message_id)
        except discord.HTTPException:
            await interaction.response.send_message(
                tr(language, "Sondage introuvable.", "Poll not found."), ephemeral=True
            )
            return
        poll = read_poll(message, get_settings(interaction.guild_id))
        if poll is None:
            return
        votes = await hydrate_votes(message)
        previous = current_vote(votes, user.id)
        if previous not in AVAILABLE_EMOJIS:
            # Vote changé entre-temps (autre clic) : rien à dropper
            await interaction.response.send_message(
                tr(language, "Tu n'es plus en Can / Can sub : rien à dropper.",
                   "You're no longer Can / Can sub: nothing to drop."),
                ephemeral=True,
            )
            return
        apply_vote(votes, user.id, user.display_name, CANT_EMOJI, late=True)
        await render_poll(message, poll, votes)
    await interaction.response.send_message(
        tr(language, "✖️ Drop confirmé. Le staff a reçu ta raison.",
           "✖️ Drop confirmed. The staff received your reason."),
        ephemeral=True,
    )
    await send_drop_log(poll, user, message, reason)
    await after_vote(poll, message, user.id, user.display_name, previous, DROPPED_EMOJI)


def when_line(poll: Poll) -> str:
    """Ligne « ⚔️ War : date » ou « 🎮 SQ : date » des messages au staff."""
    return f"{'⚔️ War' if poll.event is None else '🎮 SQ'} : <t:{poll.timestamp}:F>"


async def send_drop_log(
    poll: Poll, user: discord.abc.User, message: discord.Message, reason: str
) -> None:
    """Prévient le staff : qui, quelle war ou SQ, quand, et pourquoi (sans pinger personne)."""
    channel_id = poll.options.drop_channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    now = int(time.time())
    before = max(0, (poll.timestamp - now) // 60)
    title = message.embeds[0].title
    # Icônes plutôt que des mots : lisible quelle que soit la langue du serveur
    embed = discord.Embed(
        title=f"✖️ Drop — {title}",
        description=(
            f"👤 {user.mention} ({user.display_name})\n"
            f"{when_line(poll)}\n"
            f"🕒 Drop : <t:{now}:T> (-{format_duration(before)})\n"
            f"💬 {reason}"
        )[:4096],
        color=WAR_COLOR,
    )
    embed.add_field(name=tr(poll.options.language, "Sondage", "Poll"), value=message.jump_url)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le drop au staff ({channel_id}) : {e}")


async def send_undrop_log(
    poll: Poll, user_id: int, name: str, message: discord.Message, new_vote: str
) -> None:
    """Prévient le staff qu'un joueur Dropped a changé son vote (sans pinger personne)."""
    channel_id = poll.options.drop_channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    now = int(time.time())
    before = max(0, (poll.timestamp - now) // 60)
    title = message.embeds[0].title
    labels = dict([*POLL_OPTIONS, DROPPED])
    after = f"{new_vote} {labels[new_vote]}"
    # Mêmes icônes que le message de drop : lisible quelle que soit la langue du serveur
    embed = discord.Embed(
        title=f"↩️ {title}",
        description=(
            f"👤 <@{user_id}> ({name})\n"
            f"🔄 {DROPPED_EMOJI} {DROPPED_LABEL} → **{after}**\n"
            f"{when_line(poll)}\n"
            f"🕒 <t:{now}:T> (-{format_duration(before)})"
        ),
        color=UNDROP_COLORS[new_vote],
    )
    embed.add_field(name=tr(poll.options.language, "Sondage", "Poll"), value=message.jump_url)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le changement de vote au staff ({channel_id}) : {e}")


# --- Bouton Copier -----------------------------------------------------------

async def send_names(interaction: discord.Interaction) -> None:
    """Un message avec tous les votants, puis un par catégorie : chacun se copie d'un coup."""
    channel = interaction.channel
    if (
        interaction.message is None
        or interaction.guild_id is None
        or not isinstance(channel, discord.TextChannel)
    ):
        return
    poll = read_poll(interaction.message, get_settings(interaction.guild_id))
    if poll is None:
        return
    language = poll.options.language
    if not poll.options.copy_button:
        # Ancien bouton resté sur un sondage : il disparaîtra au prochain vote
        await interaction.response.send_message(
            tr(language, "Le bouton Copier est désactivé.", "The Copy button is turned off."),
            ephemeral=True,
        )
        return
    await interaction.response.defer(ephemeral=True, thinking=True)

    async with channel_lock(channel.id):
        try:
            message = await channel.fetch_message(interaction.message.id)
        except discord.HTTPException:
            await interaction.followup.send(
                tr(language, "Sondage introuvable.", "Poll not found."), ephemeral=True
            )
            return
        votes = await hydrate_votes(message)
        await render_poll(message, poll, votes)

    categories = [
        (f"{emoji} {label}", list(votes[emoji].values()))
        for emoji, label in [*POLL_OPTIONS, DROPPED]
        if votes[emoji]
    ]
    if not categories:
        await interaction.followup.send(
            tr(language, "Personne n'a encore répondu.", "Nobody has answered yet."),
            ephemeral=True,
        )
        return

    # Le texte copiable est dans le contenu, le titre de la catégorie dans l'embed
    everyone = [name for _, names in categories for name in names]
    for title, names in [(tr(language, "Tous", "All"), everyone), *categories]:
        await interaction.followup.send(
            ", ".join(names),
            embed=discord.Embed(title=f"{title} ({len(names)})", color=WAR_COLOR),
            ephemeral=True,
        )
