"""Wars : sondages quotidiens, votes, bouton Copier, joueurs manquants et nettoyage.

Salons, heures, messages et durées viennent des réglages du serveur (settings.py).
Comme pour les SQ, les sondages sont retrouvés dans les salons et les votes relus
depuis les réactions : rien d'autre n'est stocké.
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
from .settings import GuildSettings, get_settings
from .state import channel_lock, poll_event
from .text import send_text, tr
from .timeutil import at_time, zone

WAR_TIME_PATTERN = re.compile(r"<t:(\d+):F>")
DROPPED_EMOJI, DROPPED_LABEL = WAR_DROPPED
VOTE_EMOJIS = [emoji for emoji, _ in WAR_OPTIONS]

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
    """Poste le sondage d'une war et ses réactions."""
    embed = discord.Embed(
        title=poll_title(settings, timestamp),
        description=build_description(timestamp),
        color=WAR_COLOR,
    )
    view = WarPollView(settings.war.language) if settings.war.copy_button else discord.utils.MISSING
    message = await channel.send(embed=embed, view=view)
    war_votes[message.id] = empty_votes()
    for emoji in VOTE_EMOJIS:
        await message.add_reaction(emoji)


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


# --- Votes --------------------------------------------------------------------

def dropped_names(message: discord.Message) -> set[str]:
    """Noms affichés dans la catégorie Dropped de l'embed."""
    description = message.embeds[0].description or ""
    for part in description.split("\n\n"):
        if part.startswith(DROPPED_EMOJI) and "\n" in part:
            return set(part.split("\n", 1)[1].split(", "))
    return set()


async def hydrate_war_votes(message: discord.Message) -> Votes:
    """Votes du sondage, relus depuis les réactions s'ils ne sont pas en mémoire.

    Dropped n'est pas une réaction : ce sont des ❌ déjà affichés en Dropped.
    """
    if message.id in war_votes:
        return war_votes[message.id]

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


async def render_war_poll(
    message: discord.Message, settings: GuildSettings, timestamp: int, votes: Votes
) -> None:
    """Met à jour l'embed si les votes ont changé, et ajoute ou retire le bouton Copier."""
    embed = message.embeds[0]
    description = build_description(timestamp, votes)
    copy = settings.war.copy_button
    if description != embed.description or bool(message.components) != copy:
        await message.edit(
            embed=discord.Embed(
                title=embed.title,
                description=description,
                color=embed.color,
            ),
            view=WarPollView(settings.war.language) if copy else None,
        )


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
    """Un seul vote par joueur. Can/Can sub -> Can't peu avant la war : Dropped."""
    found = await fetch_war_poll(payload)
    if found is None:
        return
    message, timestamp = found
    emoji = str(payload.emoji)
    if emoji not in VOTE_EMOJIS:
        return

    async with channel_lock(payload.channel_id):
        # Relu après un redémarrage : la réaction est déjà dedans, il faut tout répercuter
        changed = message.id not in war_votes
        votes = await hydrate_war_votes(message)
        user_id = payload.user_id
        name = payload.member.display_name if payload.member else str(user_id)
        was_in = any(user_id in votes[e] for e in WAR_CAN_EMOJIS)
        was_dropped = user_id in votes[DROPPED_EMOJI]

        for other in VOTE_EMOJIS:
            # Un Dropped garde sa réaction ❌ : elle part aussi s'il revote
            has_other = user_id in votes[other] or (other == WAR_CANT_EMOJI and was_dropped)
            if other != emoji and has_other:
                votes[other].pop(user_id, None)
                changed = True
                try:
                    await message.remove_reaction(other, discord.Object(id=user_id))
                except discord.HTTPException:
                    pass

        late = time.time() >= timestamp - settings.war.drop_window * 60
        if emoji == WAR_CANT_EMOJI and (was_dropped or (was_in and late)):
            votes[WAR_CANT_EMOJI].pop(user_id, None)
            votes[DROPPED_EMOJI][user_id] = name
            changed = True
        else:
            if votes[DROPPED_EMOJI].pop(user_id, None) is not None:
                changed = True
            if user_id not in votes[emoji]:
                votes[emoji][user_id] = name
                changed = True

        if changed:
            await render_war_poll(message, settings, timestamp, votes)


async def on_war_reaction_remove(
    payload: discord.RawReactionActionEvent, settings: GuildSettings
) -> None:
    """Retire le vote du joueur (un ❌ retiré sort aussi de Dropped)."""
    found = await fetch_war_poll(payload)
    if found is None:
        return
    message, timestamp = found
    emoji = str(payload.emoji)
    if emoji not in VOTE_EMOJIS:
        return

    async with channel_lock(payload.channel_id):
        changed = message.id not in war_votes
        votes = await hydrate_war_votes(message)
        if votes[emoji].pop(payload.user_id, None) is not None:
            changed = True
        if emoji == WAR_CANT_EMOJI and votes[DROPPED_EMOJI].pop(payload.user_id, None):
            changed = True
        if changed:
            await render_war_poll(message, settings, timestamp, votes)


# --- Bouton Copier -----------------------------------------------------------

class WarPollView(discord.ui.View):
    """Bouton sous les sondages de war. Persistant : marche après un redémarrage."""

    def __init__(self, language: str = "fr") -> None:
        super().__init__(timeout=None)
        # Le libellé ne sert qu'à l'affichage : le clic est reconnu par custom_id
        self.copy_names.label = tr(language, "Copier", "Copy")

    @discord.ui.button(
        label="Copier",
        style=discord.ButtonStyle.secondary,
        custom_id="war:copy_names",
    )
    async def copy_names(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        """Envoie les noms en texte simple, visible seulement par celui qui clique."""
        await send_war_names(interaction)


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
    """Ajoute ou retire le bouton Copier des sondages déjà postés, selon le réglage."""
    channel_id = settings.war.channel_id
    if channel_id is None:
        return
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    async with channel_lock(channel_id):
        try:
            for timestamp, message in (await find_war_polls(channel)).items():
                if bool(message.components) != settings.war.copy_button:
                    votes = await hydrate_war_votes(message)
                    await render_war_poll(message, settings, timestamp, votes)
        except discord.HTTPException as e:
            print(f"Impossible de mettre à jour les boutons Copier ({channel_id}) : {e}")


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
        for message in deleted:
            war_votes.pop(message.id, None)
