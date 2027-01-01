"""/serveurs : liste des serveurs du bot, pour son propriétaire seulement.

Rien de privé n'est écrit ici, car le code est public :
- la commande n'existe que sur le serveur du salon TOADETTE_OWNER_CHANNEL (.env) ;
- seul le propriétaire du bot, demandé à Discord à chaque fois, peut l'utiliser ;
- la réponse n'est visible que par lui, et rien n'est écrit dans les logs.
"""
import discord
from discord import app_commands

from .client import client, text_channel, tree
from .commands import Refused
from .config import TOADETTE_COLOR, owner_channel_id
from .i18n import L, t
from .status import fetch_owner_id
from .text import ui_language

PAGE_SIZE = 4000  # Un embed contient 4096 caractères au plus


def server_line(guild: discord.Guild, language: str) -> str:
    """« **Nom** · 42 membres · ajouté le … »"""
    name = discord.utils.escape_markdown(guild.name or "?")
    parts = [f"**{name}**", t(language, "servers.members", count=guild.member_count or 0)]
    if guild.me and guild.me.joined_at:
        parts.append(t(language, "servers.joined", date=discord.utils.format_dt(guild.me.joined_at, "d")))
    return " · ".join(parts)


def pages(lines: list[str]) -> list[str]:
    """Lignes regroupées en textes qui tiennent chacun dans un embed."""
    found = [""]
    for line in lines:
        if found[-1] and len(found[-1]) + len(line) + 1 > PAGE_SIZE:
            found.append("")
        found[-1] += f"{line}\n"
    return found


@app_commands.command(name=L("cmd.servers.name"), description=L("cmd.servers.desc"))
@app_commands.default_permissions(administrator=True)  # Cachée aux autres membres
async def servers_command(interaction: discord.Interaction) -> None:
    """Liste des serveurs, du plus grand au plus petit."""
    await interaction.response.defer(ephemeral=True)
    language = ui_language(interaction)
    guilds = sorted(client.guilds, key=lambda g: g.member_count or 0, reverse=True)
    title = t(language, "servers.title", count=len(guilds))
    for page in pages([server_line(guild, language) for guild in guilds]):
        await interaction.followup.send(
            embed=discord.Embed(title=title, description=page, color=TOADETTE_COLOR), ephemeral=True
        )


@servers_command.add_check
async def only_owner(interaction: discord.Interaction) -> bool:
    """Refuse tout le monde sauf le propriétaire (y compris si Discord ne dit pas qui c'est)."""
    owner_id = await fetch_owner_id()
    if owner_id is None or interaction.user.id != owner_id:
        raise Refused("error.owner")
    return True


async def register_owner_commands() -> None:
    """Enregistre la commande sur le serveur du propriétaire. Sans salon réglé, elle n'existe nulle part."""
    channel = await text_channel(owner_channel_id())
    if channel is None:
        return
    tree.add_command(servers_command, guild=channel.guild, override=True)
    try:
        await tree.sync(guild=channel.guild)
    except discord.HTTPException as e:
        print(f"Impossible d'enregistrer la commande du propriétaire : {e}")
