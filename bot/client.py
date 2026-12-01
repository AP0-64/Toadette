"""Instance unique du client Discord et de ses commandes slash, partagées par tous les modules."""
import discord
from discord import app_commands

intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)
