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
import time
from dataclasses import dataclass

import discord

from .client import text_channel
from .config import (
    AVAILABLE_EMOJIS,
    CAN_EMOJI,
    CANT_EMOJI,
    DROPPED,
    POLL_OPTIONS,
    SQ_COLOR,
    SUB_EMOJI,
    WAR_COLOR,
)
from .i18n import REFERENCE, t
from .lobby import sync_lobby
from .settings import GuildSettings, PollSettings, database, get_settings
from .state import TITLE_PREFIX, Event, channel_lock, message_parts, poll_content, poll_event
from .text import guild_language, ui_language
from .timeutil import format_duration

DROPPED_EMOJI = DROPPED[0]
# Bouton de vote -> catégorie (les custom_id ne changent jamais : boutons persistants)
VOTE_BUTTONS = {"can": CAN_EMOJI, "sub": SUB_EMOJI, "maybe": "❔", "cant": CANT_EMOJI}
# Bouton Copier de chaque catégorie (None : tous les votants)
COPY_IDS: dict[str | None, str] = {
    None: "war:copy_names",
    **{emoji: f"war:copy:{key}" for key, emoji in VOTE_BUTTONS.items()},
    DROPPED_EMOJI: "war:copy:dropped",
}
# Les pseudos sont du texte normal (plus un embed) : « @everyone » ne doit pinger personne
NO_MENTIONS = discord.AllowedMentions.none()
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
    title: str
    timestamp: int  # Heure de la war ou de l'event
    event: Event | None  # Event SQ, None pour une war
    language: str  # Langue du serveur


def war_timestamp(message: discord.Message) -> int | None:
    """Heure d'une war si le message est un de nos sondages de war, sinon None."""
    content = poll_content(message)
    return content[1] if content and poll_event(message) is None else None


def read_poll(message: discord.Message, settings: GuildSettings) -> Poll | None:
    """Sondage de war ou de SQ (None si le message n'en est pas un)."""
    content, event = poll_content(message), poll_event(message)
    if content is None:
        return None
    options = settings.war if event is None else settings.sq
    return Poll(options, *content, event, guild_language(settings))


def shown_categories(options: PollSettings, language: str, votes: Votes) -> list[tuple[str, str, list[str]]]:
    """Catégories à afficher : emoji, titre et votants. Toutes (à 0) tant que personne n'a voté.

    Une catégorie désactivée reste affichée si des joueurs y sont déjà : personne ne disparaît.
    """
    nobody = not any(votes.values())
    return [
        (emoji, f"{emoji} **{t(language, key)} ({len(votes[emoji])})**", list(votes[emoji].values()))
        for emoji, key in [*POLL_OPTIONS, DROPPED]
        if votes[emoji] or (nobody and emoji != DROPPED_EMOJI and (emoji != SUB_EMOJI or options.sub))
    ]


def empty_votes() -> Votes:
    """Aucun vote, Dropped compris."""
    return {emoji: {} for emoji, _ in [*POLL_OPTIONS, DROPPED]}


async def send_poll(
    channel: discord.TextChannel, options: PollSettings, title: str, timestamp: int, color: int,
    language: str,
) -> discord.Message:
    """Poste un sondage vide, avec ses boutons de vote."""
    votes = empty_votes()
    view = PollView(options, title, timestamp, color, language, votes)
    message = await channel.send(view=view, allowed_mentions=NO_MENTIONS)
    _votes[message.id] = votes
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


def poll_view(poll: Poll, votes: Votes) -> "PollView":
    """Le sondage avec ces votes, selon les réglages actuels."""
    color = WAR_COLOR if poll.event is None else SQ_COLOR
    return PollView(poll.options, poll.title, poll.timestamp, color, poll.language, votes)


def poll_outdated(message: discord.Message, view: "PollView") -> bool:
    """Le message affiché (textes et boutons) est-il différent de ce qu'il devrait être ?"""
    def summary(parts) -> list:
        return [
            (part.custom_id, part.label or None) if hasattr(part, "custom_id") else part.content.strip()
            for part in parts
        ]

    expected = [
        item for item in view.walk_children() if isinstance(item, (discord.ui.TextDisplay, discord.ui.Button))
    ]
    # Nombre de blocs : les boutons de vote étaient avant dans le cadre
    return len(message.components) != len(view.children) or summary(message_parts(message)) != summary(expected)


async def refresh_buttons(message: discord.Message, settings: GuildSettings) -> None:
    """Remet à jour un sondage déjà posté, si les réglages ou l'apparence ont changé."""
    poll = read_poll(message, settings)
    if poll is None:
        return
    view = poll_view(poll, get_votes(message.id))
    if poll_outdated(message, view):
        # embed=None : les anciens sondages étaient des embeds
        await message.edit(embed=None, view=view, allowed_mentions=NO_MENTIONS)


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

class PollView(discord.ui.LayoutView):
    """Sondage : horaire, votants par catégorie (avec leur bouton Copier), puis boutons de vote."""

    def __init__(
        self, options: PollSettings, title: str, timestamp: int, color: int, language: str, votes: Votes
    ) -> None:
        super().__init__(timeout=None)
        box = discord.ui.Container(accent_color=color)
        # Titre et heure sont relus par state.py (poll_content)
        box.add_item(discord.ui.TextDisplay(f"{TITLE_PREFIX}{title}\n<t:{timestamp}:F> - <t:{timestamp}:R>"))
        for emoji, label, names in shown_categories(options, language, votes):
            text = f"{label}\n{', '.join(names)}" if names else label
            if names and options.copy_button:
                box.add_item(discord.ui.Section(text, accessory=CopyButton(emoji, t(language, "poll.copy"))))
            else:
                box.add_item(discord.ui.TextDisplay(text))
        buttons = discord.ui.ActionRow()
        for key, emoji in VOTE_BUTTONS.items():
            if emoji != SUB_EMOJI or options.sub:
                buttons.add_item(VoteButton(key, emoji))
        if options.copy_button:
            buttons.add_item(CopyButton(None, t(language, "poll.copy_all")))
        self.add_item(box)
        self.add_item(buttons)  # Sous le cadre, pas dedans


class PollButtons(discord.ui.View):
    """Tous les boutons possibles, jamais affichés ainsi : ceux des sondages marchent après un redémarrage."""

    def __init__(self) -> None:
        super().__init__(timeout=None)
        for key, emoji in VOTE_BUTTONS.items():
            self.add_item(VoteButton(key, emoji))
        for category in COPY_IDS:
            self.add_item(CopyButton(category, t(REFERENCE, "poll.copy")))


class VoteButton(discord.ui.Button):
    """Un bouton de vote : l'emoji seul, pour des boutons étroits (les noms sont dans le sondage)."""

    def __init__(self, key: str, emoji: str) -> None:
        super().__init__(emoji=emoji, custom_id=f"war:vote:{key}")
        self.vote = emoji

    async def callback(self, interaction: discord.Interaction) -> None:
        await on_vote_button(interaction, self.vote)


class CopyButton(discord.ui.Button):
    """Bouton Copier d'une catégorie (None : tous les votants)."""

    def __init__(self, category: str | None, label: str) -> None:
        super().__init__(label=label, custom_id=COPY_IDS[category])
        self.category = category

    async def callback(self, interaction: discord.Interaction) -> None:
        await send_names(interaction, self.category)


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
            embed=None, view=poll_view(poll, votes), allowed_mentions=NO_MENTIONS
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
        await message.edit(embed=None, view=poll_view(poll, votes), allowed_mentions=NO_MENTIONS)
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
        poll, message, t(poll.language, "staff.drop_title", poll=poll.title), WAR_COLOR,
        f"👤 <@{user_id}> ({name})", when_line(poll), now_line(poll, "staff.dropped_at"), f"💬 {reason}",
    )


async def send_undrop_log(poll: Poll, user_id: int, name: str, message: discord.Message, vote: str) -> None:
    """Prévient le staff qu'un joueur Dropped a changé son vote."""
    label, dropped = t(poll.language, dict(POLL_OPTIONS)[vote]), t(poll.language, DROPPED[1])
    await send_staff_log(
        poll, message, f"↩️ {poll.title}", UNDROP_COLORS[vote],
        f"👤 <@{user_id}> ({name})", f"🔄 {DROPPED_EMOJI} {dropped} → **{vote} {label}**",
        when_line(poll), now_line(poll, "staff.changed_at"),
    )


# --- Bouton Copier -----------------------------------------------------------

async def send_names(interaction: discord.Interaction, category: str | None) -> None:
    """Un seul message, visible par celui qui clique : les noms de la catégorie (None : tous)."""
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
    if category is None:
        names = [name for users in votes.values() for name in users.values()]
        title = t(language, "poll.everyone", count=len(names))
    else:
        names = list(votes[category].values())
        title = f"{category} {t(language, dict([*POLL_OPTIONS, DROPPED])[category])} ({len(names)})"
    if not names:
        await interaction.response.send_message(t(language, "poll.no_answer"), ephemeral=True)
        return
    # Le texte copiable est dans le contenu, le titre dans l'embed
    await interaction.response.send_message(
        ", ".join(names)[:2000],
        embed=discord.Embed(title=title, color=WAR_COLOR),
        ephemeral=True,
        allowed_mentions=NO_MENTIONS,
    )
