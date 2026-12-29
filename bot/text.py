"""Choix de la langue, mentions de rôles et envoi des messages réglés par les serveurs."""
import discord

from .client import client, text_channel
from .i18n import REFERENCE, resolve, t
from .settings import GuildSettings, Reminder


# --- Langue -------------------------------------------------------------------

def ui_language(interaction: discord.Interaction) -> str:
    """Langue des réponses privées et des formulaires : celle du Discord de la personne."""
    return resolve(interaction.locale)


def discord_language(guild_id: int) -> str:
    """Langue du serveur dans Discord (guild_locale), sinon anglais."""
    guild = client.get_guild(guild_id)
    return resolve(guild.preferred_locale) if guild else REFERENCE


def guild_language(settings: GuildSettings) -> str:
    """Langue des messages publics et automatiques : choisie par le serveur, sinon celle de Discord."""
    return resolve(settings.language) if settings.language else discord_language(settings.guild_id)


# --- Messages par défaut ------------------------------------------------------
# Un message jamais modifié n'est pas enregistré : il suit la langue du serveur.

def status_text(settings: GuildSettings, online: bool) -> str:
    """Message d'allumage ou d'arrêt."""
    own = settings.status.online_text if online else settings.status.offline_text
    return own or t(guild_language(settings), "default.online" if online else "default.offline")


def lineup_text(settings: GuildSettings) -> str:
    """Message qui appelle un remplaçant."""
    return settings.lineup.text or t(guild_language(settings), "default.lineup")


def reminder_text(settings: GuildSettings, reminder: Reminder) -> str:
    """Message d'un rappel quotidien."""
    if reminder.preset:
        return t(guild_language(settings), f"default.reminder.{reminder.preset}")
    return reminder.text


# --- Mentions et envoi --------------------------------------------------------

def resolve_mentions(guild: discord.Guild, text: str) -> str:
    """ "@Nom du rôle" -> vraie mention (les plus longs noms d'abord : "@En test" avant "@En")."""
    roles = sorted(
        (r for r in guild.roles if not r.is_default()),
        key=lambda r: len(r.name),
        reverse=True,
    )
    for role in roles:
        text = text.replace(f"@{role.name}", role.mention)
    return text


def mentions_to_names(guild: discord.Guild, text: str) -> str:
    """ "<@&id>" -> "@Nom du rôle", pour modifier un message dans un formulaire."""
    for role in guild.roles:
        text = text.replace(role.mention, f"@{role.name}")
    return text


async def send_text(channel_id: int, text: str) -> bool:
    """Envoie un message réglé par le serveur : les mentions (rôles, @everyone) notifient. True si envoyé."""
    channel = await text_channel(channel_id)
    if channel is None:
        return False
    content = resolve_mentions(channel.guild, text).strip()
    if not content:
        return False
    try:
        await channel.send(
            content[:2000],
            allowed_mentions=discord.AllowedMentions(everyone=True, roles=True, users=True),
        )
        return True
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le message ({channel_id}) : {e}")
        return False
