"""Wars : sondages quotidiens, votes, drops, bouton Copier, joueurs manquants et nettoyage.

Salons, heures, messages et durées viennent des réglages du serveur (settings.py).
Les sondages sont retrouvés dans les salons. On vote avec les boutons sous le
sondage : les votes sont gardés dans la base (table war_votes), puisque Discord ne
les garde pas. Les anciens sondages votés par réactions restent lus depuis leurs
réactions.

Drop : un ✅/❕ qui passe à ❌ peu avant la war (drop_window) devient ✖️ Dropped. Si le
staff a choisi un salon des drops, une popup demande d'abord la raison (obligatoire),
et le drop n'est fait qu'une fois la popup validée ; la raison part dans ce salon.
"""
import datetime
import re
import time

import discord

from .client import client
from .config import (
    WAR_CAN_EMOJIS,
    WAR_CANT_EMOJI,
    WAR_COLOR,
    WAR_DROPPED,
    WAR_OPTIONS,
    WAR_PLAYER_EMOJI,
)
from .polls import resolve_channel
from .settings import GuildSettings, database, get_settings
from .state import channel_lock, poll_event
from .text import send_text, tr, ui_language
from .timeutil import at_time, format_duration, zone

WAR_TIME_PATTERN = re.compile(r"<t:(\d+):F>")
DROPPED_EMOJI, DROPPED_LABEL = WAR_DROPPED
VOTE_EMOJIS = [emoji for emoji, _ in WAR_OPTIONS]
# Bouton de vote -> catégorie (les custom_id ne changent jamais : boutons persistants)
VOTE_BUTTONS = {"can": "✅", "sub": "❕", "maybe": "❔", "cant": "❌"}
COPY_ID = "war:copy_names"
VOTES_KEPT_DAYS = 7  # Votes plus vieux effacés de la base
# Couleur du message au staff quand un Dropped change son vote.
# 0x010101 et pas 0x000000 : Discord n'affiche pas de barre pour la couleur 0.
UNDROP_COLORS = {"✅": 0x2ECC71, "❕": 0xFFFFFF, "❔": 0x010101}

# message_id -> catégorie (emoji, dont ✖️ Dropped) -> {user_id: display_name}
Votes = dict[str, dict[int, str]]
war_votes: dict[int, Votes] = {}


# --- Sondages -----------------------------------------------------------------

def war_timestamp(message: discord.Message) -> int | None:
    """Heure d'une war si le message est un de nos sondages de war, sinon None."""
    if message.author != client.user or not message.embeds:
        return None
    if poll_event(message) is not None:
        return None  # Sondage SQ
    match = WAR_TIME_PATTERN.search(message.embeds[0].description or "")
    return int(match.group(1)) if match else None


def build_description(timestamp: int, votes: Votes | None = None) -> str:
    """Horaire (converti à l'heure de chaque membre) puis votants par catégorie."""
    parts = [f"<t:{timestamp}:F> - <t:{timestamp}:R>"]
    for emoji, label in [*WAR_OPTIONS, WAR_DROPPED]:
        users = list((votes or {}).get(emoji, {}).values())
        if votes is None and emoji != DROPPED_EMOJI:
            parts.append(f"{emoji} **{label} (0)**")
        elif users:
            parts.append(f"{emoji} **{label} ({len(users)})**\n" + ", ".join(users))
    return "\n\n".join(parts)


def empty_votes() -> Votes:
    """Aucun vote, Dropped compris."""
    return {emoji: {} for emoji in [*VOTE_EMOJIS, DROPPED_EMOJI]}


def poll_title(settings: GuildSettings, timestamp: int) -> str:
    """ "War 20" (ou "War 20:30"), à l'heure du serveur."""
    when = datetime.datetime.fromtimestamp(timestamp, zone(settings.timezone))
    hour = f"{when.hour}" if when.minute == 0 else f"{when.hour}:{when.minute:02d}"
    return f"{settings.war.title} {hour}"


async def create_war_poll(
    channel: discord.TextChannel, settings: GuildSettings, timestamp: int
) -> None:
    """Poste le sondage d'une war, avec ses boutons de vote."""
    embed = discord.Embed(
        title=poll_title(settings, timestamp),
        description=build_description(timestamp),
        color=WAR_COLOR,
    )
    message = await channel.send(embed=embed, view=poll_view(settings))
    war_votes[message.id] = empty_votes()


async def find_war_polls(channel: discord.TextChannel) -> dict[int, discord.Message]:
    """Sondages de war présents dans le salon, par heure de la war."""
    polls: dict[int, discord.Message] = {}
    async for message in channel.history(limit=100):
        timestamp = war_timestamp(message)
        if timestamp is not None:
            polls.setdefault(timestamp, message)
    return polls


def current_wars(settings: GuildSettings) -> list[int]:
    """Timestamps des wars du cycle en cours.

    Un cycle commence à l'heure des sondages (ex. 23h35) et couvre les 24h
    suivantes : ce sont les wars dont les sondages ont été postés à cette heure.
    """
    tz = zone(settings.timezone)
    now = datetime.datetime.now(tz)
    polls_at = at_time(now.date(), settings.war.polls_time, tz)
    if polls_at > now:
        polls_at = at_time(now.date() - datetime.timedelta(days=1), settings.war.polls_time, tz)
    stamps = []
    for hhmm in settings.war.hours:
        war = at_time(polls_at.date(), hhmm, tz)
        if war <= polls_at:
            war = at_time(polls_at.date() + datetime.timedelta(days=1), hhmm, tz)
        stamps.append(int(war.timestamp()))
    return sorted(stamps)


async def post_war_polls(settings: GuildSettings) -> None:
    """Poste les sondages du cycle qui manquent (wars pas encore commencées)."""
    channel_id = settings.war.channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    now = time.time()
    async with channel_lock(channel_id):
        try:
            existing = await find_war_polls(channel)
            for timestamp in current_wars(settings):
                if timestamp > now and timestamp not in existing:
                    await create_war_poll(channel, settings, timestamp)
        except discord.HTTPException as e:
            print(f"Impossible de poster les sondages de war ({channel_id}) : {e}")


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
        war_votes.pop(message_id, None)
    oldest = discord.utils.time_snowflake(
        discord.utils.utcnow() - datetime.timedelta(days=VOTES_KEPT_DAYS)
    )
    db = database()
    db.executemany("DELETE FROM war_votes WHERE message_id = ?", [(m,) for m in message_ids])
    db.execute("DELETE FROM war_votes WHERE message_id < ?", (oldest,))
    db.commit()


async def hydrate_war_votes(message: discord.Message) -> Votes:
    """Votes du sondage : en mémoire, sinon dans la base, sinon relus depuis les réactions.

    Les réactions ne servent qu'aux anciens sondages. Dropped n'y est pas une
    réaction : ce sont des ❌ déjà affichés en Dropped.
    """
    if message.id in war_votes:
        return war_votes[message.id]
    votes = load_votes(message.id)
    if votes is None:
        votes = empty_votes()
        for reaction in message.reactions:
            emoji = str(reaction.emoji)
            if emoji in VOTE_EMOJIS:
                async for user in reaction.users():
                    if client.user and user.id != client.user.id:
                        votes[emoji][user.id] = user.display_name
        dropped = dropped_names(message)
        for user_id, name in list(votes[WAR_CANT_EMOJI].items()):
            if name in dropped:
                votes[DROPPED_EMOJI][user_id] = votes[WAR_CANT_EMOJI].pop(user_id)
    war_votes[message.id] = votes
    return votes


def has_copy_button(message: discord.Message) -> bool:
    """Le message affiche-t-il le bouton Copier ?"""
    return COPY_ID in button_ids(message)


def button_ids(message: discord.Message) -> set[str]:
    """custom_id des boutons du message."""
    return {
        child.custom_id
        for row in message.components
        for child in getattr(row, "children", [])
        if getattr(child, "custom_id", None)
    }


def _look(custom_id: str | None, label: str | None, style: discord.ButtonStyle) -> tuple:
    return (custom_id, label or None, int(style.value))


def buttons_outdated(message: discord.Message, settings: GuildSettings) -> bool:
    """Les boutons du sondage ne correspondent plus (réglages, apparence, ancien sondage) ?"""
    current = [
        _look(child.custom_id, getattr(child, "label", None), child.style)
        for row in message.components
        for child in getattr(row, "children", [])
        if getattr(child, "custom_id", None) and getattr(child, "style", None) is not None
    ]
    expected = [
        _look(item.custom_id, item.label, item.style)
        for item in poll_view(settings).children
        if isinstance(item, discord.ui.Button)
    ]
    return current != expected


async def render_war_poll(
    message: discord.Message, settings: GuildSettings, timestamp: int, votes: Votes
) -> None:
    """Enregistre les votes et met à jour le sondage (embed, boutons) s'il a changé."""
    save_votes(message.id, votes)
    embed = message.embeds[0]
    description = build_description(timestamp, votes)
    if description != embed.description or buttons_outdated(message, settings):
        await message.edit(
            embed=discord.Embed(title=embed.title, description=description, color=embed.color),
            view=poll_view(settings),
        )
    await drop_old_reactions(message)


async def drop_old_reactions(message: discord.Message) -> None:
    """Ancien sondage passé aux boutons : retire ses réactions (votes déjà enregistrés avant)."""
    if not message.reactions:
        return
    try:
        await message.clear_reactions()
    except discord.HTTPException as e:
        print(f"Impossible de retirer les anciennes réactions du sondage {message.id} : {e}")


def is_late(settings: GuildSettings, timestamp: int) -> bool:
    """Assez près de la war pour qu'un ✅/❕ -> ❌ soit un drop ?"""
    return time.time() >= timestamp - settings.war.drop_window * 60


def apply_vote(votes: Votes, user_id: int, name: str, emoji: str, late: bool) -> None:
    """Un seul vote par joueur. ✅/❕ -> ❌ tardif (ou ❌ d'un Dropped) : Dropped."""
    was_in = any(user_id in votes[e] for e in WAR_CAN_EMOJIS)
    was_dropped = user_id in votes[DROPPED_EMOJI]
    for category in votes.values():
        category.pop(user_id, None)
    if emoji == WAR_CANT_EMOJI and (was_dropped or (was_in and late)):
        votes[DROPPED_EMOJI][user_id] = name
    else:
        votes[emoji][user_id] = name


def current_vote(votes: Votes, user_id: int) -> str | None:
    """Catégorie du joueur (Dropped compris), ou None."""
    return next((emoji for emoji, users in votes.items() if user_id in users), None)


# --- Votes : boutons ----------------------------------------------------------

def poll_view(settings: GuildSettings) -> "WarPollView":
    """Boutons du sondage selon les réglages."""
    return WarPollView(settings.war.language, copy=settings.war.copy_button)


class WarPollView(discord.ui.View):
    """Boutons sous les sondages : vote, et Copier. Persistants : marchent après un redémarrage."""

    def __init__(self, language: str = "fr", copy: bool = True) -> None:
        super().__init__(timeout=None)
        for key, emoji in VOTE_BUTTONS.items():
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
        await send_war_names(interaction)


async def on_vote_button(interaction: discord.Interaction, emoji: str) -> None:
    """Vote d'un joueur. Un ✅/❕ -> ❌ tardif ouvre d'abord la popup de drop (si un salon est réglé)."""
    message, channel = interaction.message, interaction.channel
    if message is None or interaction.guild_id is None or not isinstance(channel, discord.TextChannel):
        return
    timestamp = war_timestamp(message)
    if timestamp is None:
        return
    settings = get_settings(interaction.guild_id)
    user = interaction.user

    async with channel_lock(channel.id):
        votes = await hydrate_war_votes(message)
        previous = current_vote(votes, user.id)
        late = is_late(settings, timestamp)
        if previous == emoji or (emoji == WAR_CANT_EMOJI and previous == DROPPED_EMOJI):
            # Un vote se change mais ne se retire pas : recliquer dessus ne fait rien
            # (et un Dropped qui reclique ❌ reste Dropped, visible pour le staff)
            await interaction.response.defer()
            return
        if (
            emoji == WAR_CANT_EMOJI
            and previous in WAR_CAN_EMOJIS
            and late
            and settings.war.drop_channel_id is not None
        ):
            # Drop : rien ne change tant que la raison n'est pas donnée et validée
            # Popup dans la langue du Discord de la personne
            await interaction.response.send_modal(DropModal(ui_language(interaction), message.id, timestamp))
            return
        apply_vote(votes, user.id, user.display_name, emoji, late)
        save_votes(message.id, votes)
        await interaction.response.edit_message(
            embed=discord.Embed(
                title=message.embeds[0].title,
                description=build_description(timestamp, votes),
                color=message.embeds[0].color,
            ),
            view=poll_view(settings),
        )
        await drop_old_reactions(message)
    if previous == DROPPED_EMOJI:
        await send_undrop_log(
            settings, user.id, user.display_name, message, timestamp, current_vote(votes, user.id)
        )


class DropModal(discord.ui.Modal):
    """Popup de drop : la raison est obligatoire. Fermer la popup ne change rien."""

    def __init__(self, language: str, message_id: int, timestamp: int) -> None:
        super().__init__(title=tr(language, "Confirmer ton drop", "Confirm your drop"))
        self.language = language
        self.message_id = message_id
        self.timestamp = timestamp
        self.reason = discord.ui.TextInput(
            label=tr(language, "Pourquoi tu drop ?", "Why are you dropping?"),
            style=discord.TextStyle.paragraph,
            placeholder=tr(language, "Ta raison (obligatoire)", "Your reason (required)"),
            required=True,
            max_length=500,
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await confirm_drop(interaction, self.language, self.message_id, self.timestamp, self.reason.value)


async def confirm_drop(
    interaction: discord.Interaction, language: str, message_id: int, timestamp: int, reason: str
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
    settings = get_settings(interaction.guild_id)
    user = interaction.user
    async with channel_lock(channel.id):
        try:
            message = await channel.fetch_message(message_id)
        except discord.HTTPException:
            await interaction.response.send_message(
                tr(language, "Sondage introuvable.", "Poll not found."), ephemeral=True
            )
            return
        votes = await hydrate_war_votes(message)
        if current_vote(votes, user.id) not in WAR_CAN_EMOJIS:
            # Vote changé entre-temps (autre clic) : rien à dropper
            await interaction.response.send_message(
                tr(language, "Tu n'es plus en Can / Can sub : rien à dropper.",
                   "You're no longer Can / Can sub: nothing to drop."),
                ephemeral=True,
            )
            return
        apply_vote(votes, user.id, user.display_name, WAR_CANT_EMOJI, late=True)
        await render_war_poll(message, settings, timestamp, votes)
    await interaction.response.send_message(
        tr(language, "✖️ Drop confirmé. Le staff a reçu ta raison.",
           "✖️ Drop confirmed. The staff received your reason."),
        ephemeral=True,
    )
    await send_drop_log(settings, user, message, timestamp, reason)


async def send_drop_log(
    settings: GuildSettings,
    user: discord.abc.User,
    message: discord.Message,
    timestamp: int,
    reason: str,
) -> None:
    """Prévient le staff : qui, quelle war, quand, et pourquoi (sans pinger personne)."""
    channel_id = settings.war.drop_channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    now = int(time.time())
    before = max(0, (timestamp - now) // 60)
    title = message.embeds[0].title if message.embeds else settings.war.title
    # Icônes plutôt que des mots : lisible quelle que soit la langue du serveur
    embed = discord.Embed(
        title=f"✖️ Drop — {title}",
        description=(
            f"👤 {user.mention} ({user.display_name})\n"
            f"⚔️ War : <t:{timestamp}:F>\n"
            f"🕒 Drop : <t:{now}:T> (-{format_duration(before)})\n"
            f"💬 {reason}"
        )[:4096],
        color=WAR_COLOR,
    )
    embed.add_field(name=tr(settings.war.language, "Sondage", "Poll"), value=message.jump_url)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le drop au staff ({channel_id}) : {e}")


async def send_undrop_log(
    settings: GuildSettings,
    user_id: int,
    name: str,
    message: discord.Message,
    timestamp: int,
    new_vote: str | None,
) -> None:
    """Prévient le staff qu'un joueur Dropped a changé son vote (sans pinger personne)."""
    if new_vote is None:
        return
    channel_id = settings.war.drop_channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    now = int(time.time())
    before = max(0, (timestamp - now) // 60)
    title = message.embeds[0].title if message.embeds else settings.war.title
    labels = dict([*WAR_OPTIONS, WAR_DROPPED])
    after = f"{new_vote} {labels[new_vote]}"
    # Mêmes icônes que le message de drop : lisible quelle que soit la langue du serveur
    embed = discord.Embed(
        title=f"↩️ {title}",
        description=(
            f"👤 <@{user_id}> ({name})\n"
            f"🔄 {DROPPED_EMOJI} {DROPPED_LABEL} → **{after}**\n"
            f"⚔️ War : <t:{timestamp}:F>\n"
            f"🕒 <t:{now}:T> (-{format_duration(before)})"
        ),
        color=UNDROP_COLORS[new_vote],
    )
    embed.add_field(name=tr(settings.war.language, "Sondage", "Poll"), value=message.jump_url)
    try:
        await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le changement de vote au staff ({channel_id}) : {e}")


# --- Votes : anciens sondages à réactions -------------------------------------

async def fetch_war_poll(
    payload: discord.RawReactionActionEvent,
) -> tuple[discord.Message, int] | None:
    """Sondage de war visé par une réaction (et heure de la war), sinon None."""
    if client.user and payload.user_id == client.user.id:
        return None
    channel = await resolve_channel(payload.channel_id)
    if not isinstance(channel, discord.TextChannel):
        return None
    try:
        message = await channel.fetch_message(payload.message_id)
    except discord.HTTPException:
        return None
    timestamp = war_timestamp(message)
    if timestamp is None:
        return None
    return message, timestamp


async def on_war_reaction_add(
    payload: discord.RawReactionActionEvent, settings: GuildSettings
) -> None:
    """Ancien sondage à réactions : un seul vote par joueur, Dropped sans raison demandée."""
    found = await fetch_war_poll(payload)
    if found is None:
        return
    message, timestamp = found
    emoji = str(payload.emoji)
    if emoji not in VOTE_EMOJIS:
        return

    async with channel_lock(payload.channel_id):
        votes = await hydrate_war_votes(message)
        user_id = payload.user_id
        name = payload.member.display_name if payload.member else str(user_id)
        previous = current_vote(votes, user_id)
        for other in VOTE_EMOJIS:
            if other != emoji and (other == previous or (other == WAR_CANT_EMOJI and previous == DROPPED_EMOJI)):
                try:
                    await message.remove_reaction(other, discord.Object(id=user_id))
                except discord.HTTPException:
                    pass
        apply_vote(votes, user_id, name, emoji, is_late(settings, timestamp))
        await render_war_poll(message, settings, timestamp, votes)
    if previous == DROPPED_EMOJI and current_vote(votes, user_id) != DROPPED_EMOJI:
        await send_undrop_log(settings, user_id, name, message, timestamp, current_vote(votes, user_id))


async def on_war_reaction_remove(
    _payload: discord.RawReactionActionEvent, _settings: GuildSettings
) -> None:
    """Ancien sondage à réactions : retirer sa réaction ne retire pas le vote.

    Un vote se change (en réagissant autrement) mais ne se retire pas. Le bot retire
    lui-même l'ancienne réaction quand on change de vote : ce retrait est ignoré aussi.
    """


# --- Bouton Copier -----------------------------------------------------------

async def send_war_names(interaction: discord.Interaction) -> None:
    """Un message avec tous les votants, puis un par catégorie : chacun se copie d'un coup."""
    channel = interaction.channel
    if (
        interaction.message is None
        or interaction.guild_id is None
        or not isinstance(channel, discord.TextChannel)
    ):
        return
    settings = get_settings(interaction.guild_id)
    language = settings.war.language
    if not settings.war.copy_button:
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
        timestamp = war_timestamp(message)
        if timestamp is None:
            return
        votes = await hydrate_war_votes(message)
        await render_war_poll(message, settings, timestamp, votes)

    categories = [
        (f"{emoji} {label}", list(votes[emoji].values()))
        for emoji, label in [*WAR_OPTIONS, WAR_DROPPED]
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


async def refresh_copy_buttons(settings: GuildSettings) -> None:
    """Met les boutons à jour sur les sondages déjà postés (Copier ajouté ou retiré, votes)."""
    channel_id = settings.war.channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    async with channel_lock(channel_id):
        try:
            for timestamp, message in (await find_war_polls(channel)).items():
                if buttons_outdated(message, settings):
                    votes = await hydrate_war_votes(message)
                    await render_war_poll(message, settings, timestamp, votes)
        except discord.HTTPException as e:
            print(f"Impossible de mettre à jour les boutons ({channel_id}) : {e}")


# --- Joueurs manquants et nettoyage -------------------------------------------

async def missing_lines(settings: GuildSettings) -> list[str]:
    """Lignes « 21:00 : +x » des wars du cycle à qui il manque 1 à max_missing joueurs."""
    war = settings.war
    if war.channel_id is None:
        return []
    channel = await resolve_channel(war.channel_id)
    if not isinstance(channel, discord.TextChannel):
        return []
    lines = []
    async with channel_lock(war.channel_id):
        polls = await find_war_polls(channel)
        for timestamp in current_wars(settings):
            message = polls.get(timestamp)
            if message is None:
                continue
            votes = await hydrate_war_votes(message)
            missing = war.team_size - len(votes[WAR_PLAYER_EMOJI])
            if 0 < missing <= war.max_missing:
                lines.append(f"<t:{timestamp}:t> : +{missing}")
    return lines


async def send_missing(settings: GuildSettings) -> None:
    """Message des joueurs manquants (rien si aucune war n'est à 1-max_missing près)."""
    war = settings.war
    try:
        lines = await missing_lines(settings)
    except discord.HTTPException as e:
        print(f"Impossible de compter les dispos de war ({war.channel_id}) : {e}")
        return
    if not lines or war.channel_id is None:
        return
    missing = "\n".join(lines)
    if "{manquants}" in war.missing_text:
        text = war.missing_text.replace("{manquants}", missing)
    else:
        text = f"{missing}\n{war.missing_text}"
    await send_text(war.channel_id, text)


async def purge_channels(settings: GuildSettings) -> None:
    """Vide les salons à nettoyer, sauf les messages épinglés."""
    for channel_id in settings.purge.channel_ids:
        channel = await resolve_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            continue
        async with channel_lock(channel_id):
            try:
                deleted = await channel.purge(limit=None, check=lambda m: not m.pinned)
            except discord.HTTPException as e:
                print(f"Impossible de vider le salon {channel_id} : {e}")
                continue
        forget_votes([message.id for message in deleted])
