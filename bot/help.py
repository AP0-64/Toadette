"""Aide de /toadette help : une page par sujet, choisie dans un menu.

Chaque page explique en détail ce que fait le bot et toutes les commandes du sujet,
avec leurs paramètres et leurs valeurs par défaut. L'aide est dans la langue du
Discord de la personne ; ses textes sont dans bot/locales (clés help.*).
"""
import discord

from .config import TOADETTE_COLOR
from .i18n import t

# (sujet, emoji, clé du nom)
TOPICS = [
    ("home", "🏠", "page.home"),
    ("sq", "🎮", "page.sq"),
    ("war", "⚔️", "page.war"),
    ("reminders", "⏰", "page.reminders"),
    ("purge", "🧹", "page.purge"),
    ("setup", "⚙️", "help.setup"),
]
# Pages sans entrée dans le menu : page -> section du menu
SUBPAGES = {"lineup": "war"}
# Parties de chaque page : help.<sujet>.<partie>.name et help.<sujet>.<partie>
PARTS = {
    "sq": ["planning", "daily", "polls", "lobby"],
    "war": ["polls", "votes", "copy", "reminders"],
    "lineup": ["write", "check"],
    "reminders": ["when"],
    "purge": [],
    "setup": ["panel", "rights", "language", "status", "updates", "times", "messages", "off"],
}


def topic_name(key: str, lang: str) -> str:
    """Nom affiché d'une page."""
    if key == "lineup":
        return f"⚔️ {t(lang, 'page.war')} — 📋 {t(lang, 'page.lineup')}"
    return next((f"{emoji} {t(lang, name)}" for topic, emoji, name in TOPICS if topic == key), key)


def help_page(topic: str, lang: str) -> discord.Embed:
    """Page d'aide du sujet, dans la langue de la personne."""
    if topic not in PARTS:
        topic = "home"
    embed = discord.Embed(
        title=t(lang, "help.title", page=topic_name(topic, lang)),
        description=t(lang, f"help.{topic}.intro"),
        color=TOADETTE_COLOR,
    )

    def add(name: str, text: str) -> None:
        embed.add_field(name=name, value=t(lang, text)[:1024], inline=False)

    if topic == "home":
        for other, _emoji, _name in TOPICS[1:]:
            add(topic_name(other, lang), f"help.home.{other}")
    else:
        for part in PARTS[topic]:
            add(t(lang, f"help.{topic}.{part}.name"), f"help.{topic}.{part}")
        if topic != "setup":
            add(t(lang, "help.commands"), f"help.{topic}.commands")
    embed.set_footer(text=t(lang, "help.footer"))
    return embed


class HelpView(discord.ui.View):
    """Menu des pages d'aide (le message n'est visible que par la personne)."""

    def __init__(self, lang: str, topic: str = "home") -> None:
        super().__init__(timeout=15 * 60)
        self.add_item(HelpSelect(lang, topic))
        # La line-up fait partie de War : on passe de l'une à l'autre par un bouton
        if topic == "war":
            self.add_item(HelpPageButton(lang, "lineup", f"📋 {t(lang, 'page.lineup')}"))
        elif topic == "lineup":
            self.add_item(HelpPageButton(lang, "war", t(lang, "help.back_to_war.button")))


class HelpSelect(discord.ui.Select):
    """Choix de la page affichée."""

    def __init__(self, lang: str, topic: str) -> None:
        self.lang = lang
        super().__init__(
            placeholder=t(lang, "help.menu.placeholder"),
            options=[
                discord.SelectOption(
                    label=t(lang, name),
                    value=key,
                    emoji=emoji,
                    description=t(lang, f"help.{key}.summary")[:100],
                    default=key == SUBPAGES.get(topic, topic),
                )
                for key, emoji, name in TOPICS
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        topic = self.values[0]
        await interaction.response.edit_message(
            embed=help_page(topic, self.lang), view=HelpView(self.lang, topic)
        )


class HelpPageButton(discord.ui.Button):
    """Ouvre une page liée (War <-> line-up)."""

    def __init__(self, lang: str, page: str, label: str) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=1)
        self.lang = lang
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            embed=help_page(self.page, self.lang), view=HelpView(self.lang, self.page)
        )
