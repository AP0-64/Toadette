"""Langues, mentions de rôles et envoi des messages programmés."""
import discord

from .client import resolve_channel


def tr(language: str, french: str, english: str, sep: str = " / ") -> str:
    """Texte dans la langue réglée ("fr", "en" ou "fr_en" : les deux, séparés par sep)."""
    if language == "en":
        return english
    if language == "fr_en":
        return f"{french}{sep}{english}"
    return french


def ui_language(interaction: discord.Interaction) -> str:
    """Langue des réponses aux commandes : celle du Discord de la personne."""
    return "fr" if str(interaction.locale).startswith("fr") else "en"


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


async def send_text(channel_id: int, text: str) -> None:
    """Envoie un message programmé : les mentions (rôles, @everyone) notifient."""
    channel = await resolve_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    content = resolve_mentions(channel.guild, text).strip()
    if not content:
        return
    try:
        await channel.send(
            content[:2000],
            allowed_mentions=discord.AllowedMentions(everyone=True, roles=True, users=True),
        )
    except discord.HTTPException as e:
        print(f"Impossible d'envoyer le message programmé ({channel_id}) : {e}")
