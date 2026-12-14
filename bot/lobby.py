"""Lobby : fil privé ouvert à H-1 pour les joueurs 'Can'."""
import re
from datetime import datetime

import discord

from .settings import SQSettings
from .state import Event, channel_lock, find_lobbies
from .text import tr
from .timeutil import format_duration


def thread_name(event: Event, suffix: str) -> str:
    """Nom du fil : date - format - #id - suffixe (100 caractères max)."""
    dt = datetime.fromtimestamp(event.timestamp)
    date_str = f"{dt.month}/{dt.day}, {dt:%H:%M:%S}"
    return f"{date_str} - {event.format_type} - #{event.event_id} - {suffix}"[:100]


def squad_size(event: Event) -> int | None:
    """Joueurs par squad : "3v3" -> 3 (None si le format n'en donne pas, ex. FFA)."""
    match = re.search(r"(\d+)\s*v\s*\d+", event.format_type, re.IGNORECASE)
    return int(match.group(1)) if match else None


def lobby_text(event: Event, can_ids: list[int], sq: SQSettings) -> str:
    """Message d'accueil du lobby, dans la langue du salon SQ."""
    ts = event.timestamp
    name = f"**{event.format_type} (ID: #{event.event_id})**"
    delete_at = f"<t:{ts + sq.cleanup_after * 60}:t>"
    after = format_duration(sq.cleanup_after)
    size = squad_size(event)

    french = f"Vous avez voté **Can** pour {name} : l'event commence <t:{ts}:R> (<t:{ts}:t>).\n"
    english = f"You voted **Can** for {name}: the event starts <t:{ts}:R> (<t:{ts}:t>).\n"
    if sq.registration_url:
        french += (
            f"\nDiscutez ici pour former vos squads {f'de **{size}** ' if size else ''}"
            f"puis inscrivez-les ici : {sq.registration_url}\n avec la commande "
            "!c <@player2> <@player3>... (vous êtes le player 1)\n"
            "Puis les autres membres de la squad doivent confirmer "
            "leur participation avec la commande !c.\n"
            "Un fil sera créé là-bas pour chaque squad inscrite.\n"
        )
        english += (
            f"\nTalk here to form your squads {f'of **{size}** ' if size else ''}"
            f"then register them here: {sq.registration_url}\n with the command "
            "!c <@player2> <@player3>... (you are player 1)\n"
            "Then the other squad members must confirm with the command !c.\n"
            "A thread will be created there for each registered squad.\n"
        )
    else:
        french += "\nDiscutez ici pour former vos squads.\n"
        english += "\nTalk here to form your squads.\n"
    french += f"Ce fil sera automatiquement supprimé à {delete_at} ({after} après le début de l'event)."
    english += f"This thread will be deleted automatically at {delete_at} ({after} after the event starts)."

    mentions = " ".join(f"<@{uid}>" for uid in can_ids)
    return f"{mentions}\n" + tr(sq.language, french, english, sep="\n\n")


async def open_lobby(
    event: Event, channel: discord.TextChannel, can_ids: list[int], sq: SQSettings
) -> bool:
    """H-1 : crée un fil privé avec tous les 'Can'. Retourne True si le lobby est créé.

    Rien (ni fil, ni ping) tant qu'il n'y a pas assez de 'Can' pour former une squad.
    """
    if len(can_ids) < (squad_size(event) or 1):
        return False

    try:
        lobby = await channel.create_thread(
            name=thread_name(event, "Lobby"),
            type=discord.ChannelType.private_thread,
            invitable=False,
            auto_archive_duration=1440,
            reason=f"Lobby de l'event #{event.event_id}",
        )
    except (discord.Forbidden, discord.HTTPException) as e:
        print(f"Impossible de créer le lobby : {e}")
        return False

    for uid in can_ids:
        try:
            await lobby.add_user(discord.Object(id=uid))
        except discord.HTTPException:
            pass

    await lobby.send(lobby_text(event, can_ids, sq)[:2000])
    return True


async def sync_lobby(
    message: discord.Message, event: Event, user_id: int, is_can: bool, language: str
) -> None:
    """Répercute un changement de vote 'Can' sur le lobby déjà ouvert."""
    channel = message.channel
    if not isinstance(channel, discord.TextChannel):
        return
    async with channel_lock(channel.id):
        lobby = (await find_lobbies(channel)).get(event.event_id)
        if lobby is None:
            return
        try:
            if is_can:
                await lobby.add_user(discord.Object(id=user_id))
                await lobby.send(tr(
                    language,
                    f"<@{user_id}> a rejoint le lobby.",
                    f"<@{user_id}> joined the lobby.",
                ))
            else:
                await lobby.remove_user(discord.Object(id=user_id))
        except discord.HTTPException:
            pass


async def delete_lobby(lobby: discord.Thread) -> None:
    """Supprime le lobby d'un event terminé."""
    try:
        await lobby.delete()
    except discord.NotFound:
        pass  # Déjà supprimé à la main
    except discord.HTTPException as e:
        print(f"Impossible de supprimer le fil {lobby.id} : {e}")
