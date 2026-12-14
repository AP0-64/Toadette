"""Instance unique du client Discord et de ses commandes slash, partagées par tous les modules."""
import discord
from discord import app_commands

intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)


async def resolve_channel(channel_id: int):
    """Retourne le salon depuis le cache, sinon via l'API (None en cas d'échec)."""
    channel = client.get_channel(channel_id)
    if channel is not None:
        return channel
    try:
        return await client.fetch_channel(channel_id)
    except discord.NotFound:
        print(f"Salon introuvable (channel_id={channel_id}), entrée ignorée.")
    except discord.HTTPException as e:
        print(f"Erreur HTTP en récupérant le salon : {e}")
    return None
