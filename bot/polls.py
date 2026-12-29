"""Sondages à boutons, communs aux wars et aux SQ : votes, drops, bouton Copier.

On vote avec les boutons sous le sondage : les votes sont gardés dans la base (table
war_votes), puisque Discord ne les garde pas.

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

from .client import client, text_channel
from .config import (
    AVAILABLE_EMOJIS,
    CAN_EMOJI,
    CANT_EMOJI,
    DROPPED,
    POLL_OPTIONS,
    SUB_EMOJI,
    WAR_COLOR,
)
from .i18n import REFERENCE, t
from .lobby import sync_lobby
from .settings import GuildSettings, PollSettings, database, get_settings
from .state import POLL_TIME_PATTERN, Event, channel_lock, poll_event
from .text import guild_language, ui_language
from .timeutil import format_duration

DROPPED_EMOJI = DROPPED[0]
# Titre d'une catégorie dans un sondage : « ✅ **Can (3)** »
CATEGORY = re.compile(r"^(\S+) \*\*(.+) \(\d+\)\*\*$", re.MULTILINE)
# Bouton de vote -> catégorie (les custom_id ne changent jamais : boutons persistants)
VOTE_BUTTONS = {"can": CAN_EMOJI, "sub": SUB_EMOJI, "maybe": "❔", "cant": CANT_EMOJI}
COPY_ID = "war:copy_names"
VOTES_KEPT_DAYS = 7  # Votes plus vieux effacés de la base
# Couleur du message au staff quand un Dropped change son vote.
# 0x010101 et pas 0x000000 : Discord n'affiche pas de barre pour la couleur 0.
UNDROP_COLORS = {CAN_EMOJI: 0x2ECC71, SUB_EMOJI: 0xFFFFFF, "❔": 0x010101}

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
    language: str  # Langue du serveur


def war_timestamp(message: discord.Message) -> int | None:
    """Heure d'une war si le message est un de nos sondages de war, sinon None."""
    if message.author != client.user or not message.embeds:
        return None
    if message.embeds[0].fields or poll_event(message) is not None:
        return None  # Message de drop (il a un champ), ou sondage SQ
    match = POLL_TIME_PATTERN.search(message.embeds[0].description or "")
    return int(match.group(1)) if match else None


def read_poll(message: discord.Message, settings: GuildSettings) -> Poll | None:
    """Sondage de war ou de SQ (None si le message n'en est pas un)."""
    event, language = poll_event(message), guild_language(settings)
    if event is not None:
        return Poll(settings.sq, event.timestamp, event, language)
    timestamp = war_timestamp(message)
    return Poll(settings.war, timestamp, None, language) if timestamp is not None else None


def build_description(
    timestamp: int, options: PollSettings, language: str, votes: Votes | None = None
) -> str:
    """Horaire (converti à l'heure de chaque membre) puis votants par catégorie.

    Une catégorie désactivée reste affichée si des joueurs y sont déjà : personne ne disparaît.
    """
    parts = [f"<t:{timestamp}:F> - <t:{timestamp}:R>"]
    for emoji, key in [*POLL_OPTIONS, DROPPED]:
        label = t(language, key)
        users = list((votes or {}).get(emoji, {}).values())
        if votes is None and emoji != DROPPED_EMOJI and (emoji != SUB_EMOJI or options.sub):
            parts.append(f"{emoji} **{label} (0)**")
        elif users:
            parts.append(f"{emoji} **{label} ({len(users)})**\n" + ", ".join(users))
    return "\n\n".join(parts)


def empty_votes() -> Votes:
    """Aucun vote, Dropped compris."""
    return {emoji: {} for emoji, _ in [*POLL_OPTIONS, DROPPED]}


async def send_poll(
    channel: discord.TextChannel, options: PollSettings, title: str, timestamp: int, color: int,
    language: str,
) -> discord.Message:
    """Poste un sondage vide, avec ses boutons de vote."""
    embed = discord.Embed(title=title, description=build_description(timestamp, options, language), color=color)
    message = await channel.send(embed=embed, view=poll_view(options, language))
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

def get_votes(message_id: int) -> Votes:
    """Votes du sondage : en mémoire, sinon relus dans la base."""
    if message_id not in _votes:
        votes = empty_votes()
        rows = database().execute(
            "SELECT user_id, emoji, name FROM war_votes WHERE message_id = ?", (message_id,)
        )
        for user_id, emoji, name in rows:
            votes[emoji][user_id] = name
        _votes[message_id] = votes
    return _votes[message_id]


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


def poll_embed(message: discord.Message, poll: Poll, votes: Votes) -> discord.Embed:
    """Embed du sondage avec ces votes (titre et couleur inchangés)."""
    return discord.Embed(
        title=message.embeds[0].title,
        description=build_description(poll.timestamp, poll.options, poll.language, votes),
        color=message.embeds[0].color,
    )


def poll_outdated(message: discord.Message, poll: Poll) -> bool:
    """Les boutons ou la langue du sondage ne correspondent plus aux réglages (ou à l'apparence actuelle) ?"""
    labels = {emoji: t(poll.language, key) for emoji, key in [*POLL_OPTIONS, DROPPED]}
    shown = CATEGORY.findall(message.embeds[0].description or "")
    if any(emoji in labels and label != labels[emoji] for emoji, label in shown):
        return True
    current = [
        (button.custom_id, button.label or None, button.style)
        for row in message.components if isinstance(row, discord.ActionRow)
        for button in row.children if isinstance(button, discord.Button)
    ]
    expected = [
        (button.custom_id, button.label or None, button.style)
        for button in poll_view(poll.options, poll.language).children if isinstance(button, discord.ui.Button)
    ]
    return current != expected


async def refresh_buttons(message: discord.Message, settings: GuildSettings) -> None:
    """Remet à jour les boutons d'un sondage déjà posté, si les réglages ont changé."""
    poll = read_poll(message, settings)
    if poll is not None and poll_outdated(message, poll):
        await message.edit(
            embed=poll_embed(message, poll, get_votes(message.id)), view=poll_view(poll.options, poll.language)
        )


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

def poll_view(options: PollSettings, language: str) -> "PollView":
    """Boutons du sondage selon les réglages, dans la langue du serveur."""
    return PollView(language, copy=options.copy_button, sub=options.sub)


class PollView(discord.ui.View):
    """Boutons sous les sondages : vote, et Copier. Persistants : marchent après un redémarrage."""

    def __init__(self, language: str = REFERENCE, copy: bool = True, sub: bool = True) -> None:
        super().__init__(timeout=None)
        for key, emoji in VOTE_BUTTONS.items():
            if emoji == SUB_EMOJI and not sub:
                continue
            self.add_item(VoteButton(key, emoji))
        if copy:
            self.add_item(CopyButton(t(language, "poll.copy")))


class VoteButton(discord.ui.Button):
    """Un bouton de vote : l'emoji seul, pour des boutons étroits (les noms sont dans le sondage)."""

    def __init__(self, key: str, emoji: str) -> None:
        super().__init__(emoji=emoji, custom_id=f"war:vote:{key}", row=0)
        self.vote = emoji

    async def callback(self, interaction: discord.Interaction) -> None:
        await on_vote_button(interaction, self.vote)


class CopyButton(discord.ui.Button):
    """Bouton Copier : les noms en texte simple, visibles seulement par celui qui clique."""

    def __init__(self, label: str) -> None:
        # Sur la même ligne que les votes : une seule rangée, à peu près de la largeur du sondage
        super().__init__(label=label, custom_id=COPY_ID, row=0)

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
        votes = get_votes(message.id)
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
            embed=poll_embed(message, poll, votes), view=poll_view(options, poll.language)
        )
    await after_vote(poll, message, user.id, user.display_name, previous, emoji)


async def after_vote(
    poll: Poll, message: discord.Message, user_id: int, name: str, previous: str | None, new: str
) -> None:
    """Suites d'un changement de vote : staff prévenu si un Dropped revient, lobby SQ mis à jour."""
    if previous == DROPPED_EMOJI and new in UNDROP_COLORS:
        await send_undrop_log(poll, user_id, name, message, new)
    if poll.event is not None and (previous == CAN_EMOJI) != (new == CAN_EMOJI):
        await sync_lobby(message, poll.event, user_id, new == CAN_EMOJI, poll.language)


class DropModal(discord.ui.Modal):
    """Popup de drop : la raison est obligatoire. Fermer la popup ne change rien."""

    def __init__(self, language: str, message_id: int) -> None:
        super().__init__(title=t(language, "drop.form.title"))
        self.language = language
        self.message_id = message_id
        self.reason = discord.ui.TextInput(
            label=t(language, "drop.form.label"),
            style=discord.TextStyle.paragraph,
            placeholder=t(language, "drop.form.placeholder"),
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
        await interaction.response.send_message(t(language, "drop.reason_required"), ephemeral=True)
        return
    channel = interaction.channel
    if interaction.guild_id is None or not isinstance(channel, discord.TextChannel):
        return
    user = interaction.user
    async with channel_lock(channel.id):
        try:
            message = await channel.fetch_message(message_id)
        except discord.HTTPException:
            await interaction.response.send_message(t(language, "poll.not_found"), ephemeral=True)
            return
        poll = read_poll(message, get_settings(interaction.guild_id))
        if poll is None:
            return
        votes = get_votes(message.id)
        previous = current_vote(votes, user.id)
        if previous not in AVAILABLE_EMOJIS:
            # Vote changé entre-temps (autre clic) : rien à dropper
            await interaction.response.send_message(t(language, "drop.nothing"), ephemeral=True)
            return
        apply_vote(votes, user.id, user.display_name, CANT_EMOJI, late=True)
        save_votes(message.id, votes)
        await message.edit(embed=poll_embed(message, poll, votes), view=poll_view(poll.options, poll.language))
    await interaction.response.send_message(t(language, "drop.confirmed"), ephemeral=True)
    await send_drop_log(poll, user.id, user.display_name, message, reason)
    await after_vote(poll, message, user.id, user.display_name, previous, DROPPED_EMOJI)


async def send_staff_log(
    poll: Poll, message: discord.Message, title: str, color: int, *lines: str
) -> None:
    """Message au staff dans le salon des drops, s'il est réglé (sans pinger personne)."""
    channel = await text_channel(poll.options.drop_channel_id)
    if channel is None:
        return
    embed = discord.Embed(title=title, description="\n".join(lines)[:4096], color=color)
    embed.add_field(name=t(poll.language, "staff.poll"), value=message.jump_url)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"Impossible de prévenir le staff ({channel.id}) : {e}")


def when_line(poll: Poll) -> str:
    """Ligne « ⚔️ War : date » ou « 🎮 SQ : date » des messages au staff."""
    return t(poll.language, "staff.war" if poll.event is None else "staff.sq", time=f"<t:{poll.timestamp}:F>")


def now_line(poll: Poll, key: str) -> str:
    """Heure actuelle, et temps restant avant l'event : « 🕒 21:04:12 (-56min) »."""
    now = int(time.time())
    left = format_duration(max(0, (poll.timestamp - now) // 60), poll.language)
    return t(poll.language, key, time=f"<t:{now}:T>", left=left)


async def send_drop_log(poll: Poll, user_id: int, name: str, message: discord.Message, reason: str) -> None:
    """Prévient le staff d'un drop : qui, quelle war ou SQ, quand, et pourquoi."""
    await send_staff_log(
        poll, message, t(poll.language, "staff.drop_title", poll=message.embeds[0].title), WAR_COLOR,
        f"👤 <@{user_id}> ({name})", when_line(poll), now_line(poll, "staff.dropped_at"), f"💬 {reason}",
    )


async def send_undrop_log(poll: Poll, user_id: int, name: str, message: discord.Message, vote: str) -> None:
    """Prévient le staff qu'un joueur Dropped a changé son vote."""
    label, dropped = t(poll.language, dict(POLL_OPTIONS)[vote]), t(poll.language, DROPPED[1])
    await send_staff_log(
        poll, message, f"↩️ {message.embeds[0].title}", UNDROP_COLORS[vote],
        f"👤 <@{user_id}> ({name})", f"🔄 {DROPPED_EMOJI} {dropped} → **{vote} {label}**",
        when_line(poll), now_line(poll, "staff.changed_at"),
    )


# --- Bouton Copier -----------------------------------------------------------

async def send_names(interaction: discord.Interaction) -> None:
    """Un message avec tous les votants, puis un par catégorie : chacun se copie d'un coup."""
    message = interaction.message
    if message is None or interaction.guild_id is None:
        return
    poll = read_poll(message, get_settings(interaction.guild_id))
    if poll is None:
        return
    language = ui_language(interaction)  # Réponse privée : langue de la personne qui clique
    if not poll.options.copy_button:
        # Ancien bouton resté sur un sondage : il disparaîtra au prochain vote
        await interaction.response.send_message(t(language, "poll.copy_off"), ephemeral=True)
        return

    votes = get_votes(message.id)
    categories = [
        (f"{emoji} {t(language, key)} ({len(votes[emoji])})", list(votes[emoji].values()))
        for emoji, key in [*POLL_OPTIONS, DROPPED]
        if votes[emoji]
    ]
    if not categories:
        await interaction.response.send_message(t(language, "poll.no_answer"), ephemeral=True)
        return

    # Le texte copiable est dans le contenu, le titre de la catégorie dans l'embed
    await interaction.response.defer(ephemeral=True, thinking=True)
    everyone = [name for _, names in categories for name in names]
    for title, names in [(t(language, "poll.everyone", count=len(everyone)), everyone), *categories]:
        await interaction.followup.send(
            ", ".join(names),
            embed=discord.Embed(title=title, color=WAR_COLOR),
            ephemeral=True,
        )
