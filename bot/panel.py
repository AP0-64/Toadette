"""Panneau /toadette config : une page d'accueil, une page par section, une sous-page par thème.

Le panneau n'est visible que par la personne qui l'a ouvert. Chaque modification est
enregistrée tout de suite. Les formulaires sont dans forms.py.

Les pages utilisent les composants « V2 » de Discord : un encadré qui contient des
lignes (texte à gauche, bouton à droite), des menus et des séparateurs. Limites de
Discord par message : 40 composants et 4000 caractères en tout.
"""
import datetime
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import discord
from discord import ButtonStyle, ui

from . import forms
from .client import client
from .config import TOADETTE_COLOR
from .forms import TEXT_CHANNELS
from .reminders import MAX_REMINDERS, repeat_text
from .settings import (
    LANGUAGES,
    CustomReminder,
    GuildSettings,
    PollSettings,
    Reminder,
    get_settings,
    save_settings,
)
from .sq import load_planning, post_sq_polls
from .state import Event
from .text import tr
from .timeutil import format_duration, zone
from .updates import announce_to
from .war import post_war_polls

PER_PAGE = 5  # Rappels affichés par page
# Discord n'accepte plus de réponse 15 min après un clic : le panneau se ferme juste avant
TIMEOUT = 14 * 60
VOICE_CHANNELS = [discord.ChannelType.voice, discord.ChannelType.stage_voice]

# page -> (page parente, emoji, nom FR, nom EN)
PAGES: dict[str, tuple[str | None, str, str, str]] = {
    "home": (None, "🏠", "Accueil", "Home"),
    "general": ("home", "⚙️", "Général", "General"),
    "status": ("general", "💬", "Allumage et arrêt", "Start and stop"),
    "updates": ("general", "🆕", "Mises à jour", "Updates"),
    "sq": ("home", "🎮", "SQ", "SQ"),
    "sq_channel": ("sq", "📍", "Salon et langue", "Channel and language"),
    "sq_planning": ("sq", "📅", "Planning", "Schedule"),
    "sq_polls": ("sq", "📊", "Sondages", "Polls"),
    "sq_lobby": ("sq", "🚪", "Lobby", "Lobby"),
    "sq_reminders": ("sq", "⏰", "Rappels quotidiens", "Daily reminders"),
    "sq_drops": ("sq", "✖️", "Drops", "Drops"),
    "war": ("home", "⚔️", "War", "War"),
    "war_channel": ("war", "📍", "Salon et langue", "Channel and language"),
    "war_polls": ("war", "📊", "Sondages", "Polls"),
    "war_reminders": ("war", "⏰", "Rappels quotidiens", "Daily reminders"),
    "war_missing": ("war", "👥", "Joueurs manquants", "Missing players"),
    "war_drops": ("war", "✖️", "Drops", "Drops"),
    "lineup": ("war", "📋", "Line-up", "Line-up"),
    "reminders": ("home", "⏰", "Rappels", "Reminders"),
    "purge": ("home", "🧹", "Nettoyage", "Cleanup"),
}
SECTIONS = [page for page, (parent, *_) in PAGES.items() if parent == "home"]

Run = Callable[[discord.Interaction], Awaitable[None]]


def shorten(text: str, limit: int) -> str:
    """Coupe un texte trop long, sans laisser une mention coupée en deux (<@&1234…)."""
    return re.sub(r"<[^<>\s]*$", "", text[:limit]).rstrip() + "…" if len(text) > limit else text


def one_line(text: str, limit: int) -> str:
    """Aperçu d'un message sur une seule ligne."""
    return shorten(" ⏎ ".join(line.strip() for line in text.splitlines() if line.strip()), limit)


def quote(text: str, limit: int = 800) -> str:
    """Message affiché en citation, tel qu'il sera envoyé."""
    return "\n".join(f"> {line}" for line in shorten(text, limit).splitlines())


# --- Composants ---------------------------------------------------------------

class Action(ui.Button):
    """Bouton qui appelle une fonction."""

    def __init__(self, label: str, run: Run, style: ButtonStyle = ButtonStyle.secondary, **kwargs) -> None:
        super().__init__(label=label, style=style, **kwargs)
        self.run = run

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.run(interaction)


class ChannelPicker(ui.ChannelSelect):
    """Choix d'un ou plusieurs salons. Tout retirer est accepté."""

    def __init__(self, picked: Callable[[discord.Interaction, list[int]], Awaitable[None]], **kwargs) -> None:
        super().__init__(min_values=0, **kwargs)
        self.picked = picked

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.picked(interaction, [c.id for c in self.values])


class Menu(ui.Select):
    """Menu à un seul choix."""

    def __init__(self, picked: Callable[[discord.Interaction, str], Awaitable[None]], **kwargs) -> None:
        super().__init__(**kwargs)
        self.picked = picked

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.picked(interaction, self.values[0])


# --- Panneau ------------------------------------------------------------------

class ConfigPanel(ui.LayoutView):
    """Affiche une page. notice : confirmation affichée au-dessus (réponse à une commande)."""

    def __init__(self, guild: discord.Guild, lang: str, page: str = "home", notice: str = "") -> None:
        super().__init__(timeout=TIMEOUT)
        self.guild = guild
        self.lang = lang
        self.page = page
        self.notice = notice
        self.list_page = 0  # Page de la liste de rappels
        self.reminder: Reminder | CustomReminder | None = None  # Rappel ouvert
        self.last: discord.Interaction | None = None  # Pour fermer le panneau à la fin
        self.box: ui.Container = ui.Container()
        self.build()

    # --- Outils

    @property
    def settings(self) -> GuildSettings:
        """Réglages à jour du serveur."""
        return get_settings(self.guild.id)

    @property
    def section(self) -> str:
        """Section de la page affichée ("sq", "war"…)."""
        parent = PAGES[self.page][0]
        return self.page if parent in (None, "home") else parent

    def t(self, french: str, english: str) -> str:
        """Texte dans la langue de la personne."""
        return tr(self.lang, french, english)

    def name(self, page: str) -> str:
        """Nom d'une page, avec son emoji."""
        _, emoji, french, english = PAGES[page]
        return f"{emoji} {self.t(french, english)}"

    def channel(self, channel_id: int | None) -> str:
        """Mention du salon, ou « aucun »."""
        return f"<#{channel_id}>" if channel_id else self.t("aucun salon", "no channel")

    def existing(self, channel_ids: Iterable[int | None]) -> list[discord.Object]:
        """Salons à présélectionner dans un menu (Discord refuse ceux qui ont été supprimés)."""
        return [discord.Object(id=c) for c in channel_ids if c and self.guild.get_channel(c)]

    def poll_options(self) -> PollSettings:
        """Réglages des sondages de la section ouverte."""
        return self.settings.polls(self.section)

    def daily_reminders(self) -> list[Reminder]:
        """Rappels quotidiens de la section ouverte."""
        return self.settings.daily_reminders(self.section)

    # --- Navigation et enregistrement

    async def open(self, interaction: discord.Interaction) -> None:
        """Première réponse : le panneau, visible seulement par la personne."""
        self.last = interaction
        await interaction.response.send_message(
            view=self, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
        )

    async def refresh(self, interaction: discord.Interaction) -> None:
        """Réaffiche la page à jour (après un clic ou un formulaire)."""
        self.notice = ""
        self.build()
        self.last = interaction
        await interaction.response.edit_message(view=self, allowed_mentions=discord.AllowedMentions.none())

    def go(self, page: str) -> Run:
        """Action : ouvrir une page."""
        async def run(interaction: discord.Interaction) -> None:
            self.page, self.list_page, self.reminder = page, 0, None
            await self.refresh(interaction)
        return run

    def form(self, modal: Callable[..., ui.Modal], *args: Any) -> Run:
        """Action : ouvrir un formulaire."""
        async def run(interaction: discord.Interaction) -> None:
            await interaction.response.send_modal(modal(self, *args))
        return run

    def change(self, target: Any, attribute: str, value: Any) -> Run:
        """Action : donner cette valeur à un réglage."""
        async def run(interaction: discord.Interaction) -> None:
            setattr(target, attribute, value)
            await self.save(interaction, self.settings)
        return run

    async def save(self, interaction: discord.Interaction, settings: GuildSettings) -> None:
        """Enregistre, réaffiche, puis applique les effets immédiats."""
        save_settings(settings)
        await self.refresh(interaction)
        await after_change(settings, self.page)

    async def on_timeout(self) -> None:
        """Panneau inactif : remplacé par un message, plutôt que des boutons qui échouent."""
        if self.last is None:
            return
        self.clear_items()
        self.add_item(ui.TextDisplay(self.t(
            "-# ⌛ Panneau fermé. Tes réglages sont enregistrés : `/toadette config` pour le rouvrir.",
            "-# ⌛ Panel closed. Your settings are saved: `/toadette config` to open it again.",
        )))
        try:
            await self.last.edit_original_response(view=self)
        except discord.HTTPException:
            pass  # Message fermé par la personne, ou trop vieux

    # --- Briques des pages

    def text(self, content: str) -> None:
        """Ajoute un texte."""
        self.box.add_item(ui.TextDisplay(content))

    def line(self) -> None:
        """Ajoute un trait de séparation."""
        self.box.add_item(ui.Separator())

    def row(self, title: str, detail: str, button: ui.Button) -> None:
        """Ajoute une ligne : titre et détail à gauche, bouton à droite."""
        self.box.add_item(ui.Section(ui.TextDisplay(f"**{title}**\n{detail}"), accessory=button))

    def edit_row(self, title: str, detail: str, modal: Callable[..., ui.Modal]) -> None:
        """Ligne avec un bouton Modifier, qui ouvre un formulaire."""
        self.row(title, detail, Action(self.t("Modifier", "Edit"), self.form(modal), ButtonStyle.primary))

    def page_row(self, page: str, detail: str, title: str | None = None, label: str | None = None) -> None:
        """Ligne avec un bouton qui ouvre une autre page."""
        self.row(title or self.name(page), detail, Action(label or self.t("Ouvrir", "Open"), self.go(page)))

    def toggle_row(
        self, title: str, detail: str, target: Any, attribute: str, off: Any = False, on: Any = True
    ) -> None:
        """Ligne avec un interrupteur : vert si activé, gris sinon."""
        active = getattr(target, attribute) != off
        self.row(title, f"-# {detail}", Action(
            self.t("Activé", "On") if active else self.t("Désactivé", "Off"),
            self.change(target, attribute, off if active else on),
            ButtonStyle.success if active else ButtonStyle.secondary,
        ))

    def channel_menu(self, title: str, hint: str, target: Any, attribute: str = "channel_id") -> None:
        """Titre puis menu de choix d'un salon."""
        async def picked(interaction: discord.Interaction, ids: list[int]) -> None:
            await self.change(target, attribute, ids[0] if ids else None)(interaction)

        self.text(f"**{title}**\n-# {hint}")
        self.box.add_item(ui.ActionRow(ChannelPicker(
            picked, channel_types=TEXT_CHANNELS, default_values=self.existing([getattr(target, attribute)]),
            placeholder=self.t("Choisir un salon", "Pick a channel"),
        )))

    def channels_menu(
        self, title: str, hint: str, target: Any, attribute: str, types: list[discord.ChannelType]
    ) -> None:
        """Titre puis menu de choix de plusieurs salons."""
        async def picked(interaction: discord.Interaction, ids: list[int]) -> None:
            await self.change(target, attribute, ids)(interaction)

        self.text(f"**{title}**\n-# {hint}")
        self.box.add_item(ui.ActionRow(ChannelPicker(
            picked, channel_types=types, max_values=25,
            default_values=self.existing(getattr(target, attribute)[:25]),
            placeholder=self.t("Choisir des salons", "Pick channels"),
        )))

    def language_menu(self, hint: str, target: Any) -> None:
        """Titre puis menu de la langue."""
        async def picked(interaction: discord.Interaction, value: str) -> None:
            await self.change(target, "language", value)(interaction)

        self.text(f"**{self.t('Langue', 'Language')}**\n-# {hint}")
        self.box.add_item(ui.ActionRow(Menu(picked, options=[
            discord.SelectOption(label=label, value=value, default=value == target.language)
            for value, label in LANGUAGES.items()
        ])))

    def intro(self, summary: str, active: bool | None = None) -> None:
        """Titre de la page (avec le chemin et l'état) et une phrase d'explication."""
        parent = PAGES[self.page][0]
        path = f"-# {self.name(parent)} ›\n" if parent not in (None, "home") else ""
        state = "" if active is None else (
            f"\n{self.t('🟢 Activé', '🟢 On') if active else self.t('⚪ Désactivé', '⚪ Off')}"
        )
        self.text(f"{path}## {self.name(self.page)}{state}\n{summary}")
        self.line()

    def off_button(self, target: Any, label: str | None = None) -> ui.Button:
        """Bouton rouge : retire le salon, ce qui désactive la fonction."""
        return Action(
            label or self.t("Désactiver", "Turn off"), self.change(target, "channel_id", None), ButtonStyle.danger
        )

    # --- Construction

    def build(self) -> None:
        """(Re)crée la page affichée : contenu, boutons du bas, menu de navigation."""
        self.clear_items()
        self.box = ui.Container(accent_colour=TOADETTE_COLOR)
        if self.notice:
            self.text(self.notice)
            self.line()
        if self.reminder is not None and not any(r is self.reminder for r in self.reminder_list()):
            self.reminder = None  # Envoyé ou supprimé entre-temps
        if self.reminder is not None:
            buttons = self.reminder_page(self.reminder)
        else:
            buttons = getattr(self, f"page_{self.page}")() or []
        back = PAGES[self.page][0] if self.reminder is None else self.page
        if back is not None:
            buttons = [Action(self.t("⬅️ Retour", "⬅️ Back"), self.go(back)), *buttons]
        self.line()
        if buttons:
            self.box.add_item(ui.ActionRow(*buttons))

        async def navigate(interaction: discord.Interaction, page: str) -> None:
            await self.go(page)(interaction)

        self.box.add_item(ui.ActionRow(Menu(navigate, placeholder=self.t("Aller à…", "Go to…"), options=[
            discord.SelectOption(
                label=self.t(*PAGES[page][2:]), emoji=PAGES[page][1], value=page, default=page == self.section
            )
            for page in ("home", *SECTIONS)
        ])))
        self.add_item(self.box)

    # --- Accueil et général

    def page_home(self) -> None:
        """État de chaque section."""
        s = self.settings
        now = datetime.datetime.now(zone(s.timezone))
        title = self.t(
            "## Toadette\nRéglages du serveur. Chaque changement est enregistré tout de suite.",
            "## Toadette\nServer settings. Every change is saved right away.",
        )
        if client.user is not None:
            self.box.add_item(ui.Section(
                ui.TextDisplay(title), accessory=ui.Thumbnail(client.user.display_avatar.url)
            ))
        else:
            self.text(title)
        self.line()

        purge_on = bool(s.purge.channel_ids and s.purge.time)
        count, emptied = len(s.reminders), len(s.purge.channel_ids)
        details: dict[str, tuple[bool | None, str]] = {
            "general": (None, f"`{s.timezone}` · {self.t('il est', 'now')} {now:%H:%M}"),
            "sq": (bool(s.sq.channel_id), self.t(
                f"{self.channel(s.sq.channel_id)} · sondages à {s.sq.polls_time}",
                f"{self.channel(s.sq.channel_id)} · polls at {s.sq.polls_time}",
            )),
            "war": (
                bool(s.war.channel_id),
                f"{self.channel(s.war.channel_id)} · {one_line(', '.join(s.war.hours), 60)}",
            ),
            "reminders": (bool(count), self.t(
                f"{count} prévu{'s' if count > 1 else ''} · prochain <t:{s.reminders[0].next_at}:R>",
                f"{count} scheduled · next <t:{s.reminders[0].next_at}:R>",
            ) if count else ""),
            "purge": (purge_on, self.t(
                f"{emptied} salon{'s' if emptied > 1 else ''} à {s.purge.time}",
                f"{emptied} channel{'s' if emptied > 1 else ''} at {s.purge.time}",
            )),
        }
        for page in SECTIONS:
            active, detail = details[page]
            dot = "" if active is None else "🟢 " if active else "⚪ "
            if active is False and page == "reminders":
                detail = self.t("Aucun rappel prévu", "No reminder scheduled")
            elif active is False:
                detail = self.t("Désactivé", "Off")
            self.page_row(page, detail, title=f"{dot}{self.name(page)}", label=self.t("Régler", "Set up"))

    def page_general(self) -> None:
        """Fuseau, messages d'allumage, annonces."""
        s = self.settings
        now = datetime.datetime.now(zone(s.timezone))
        self.intro(self.t("Ce qui concerne tout le serveur.", "What applies to the whole server."))
        self.edit_row(
            self.t("🌍 Fuseau horaire", "🌍 Time zone"),
            f"`{s.timezone}` · {self.t('il est', 'now')} {now:%H:%M}\n"
            + self.t("-# Toutes les heures du panneau sont dans ce fuseau.", "-# Every time in this panel uses it."),
            forms.TimezoneModal,
        )
        off = self.t("Désactivé", "Off")
        self.page_row("status", self.channel(s.status.channel_id) if s.status.channel_id else off)
        self.page_row(
            "updates",
            f"{self.channel(s.updates.channel_id)} · {LANGUAGES[s.updates.language]}"
            if s.updates.channel_id else off,
        )

    def page_status(self) -> list[ui.Button]:
        """Messages d'allumage et d'arrêt."""
        status = self.settings.status
        self.intro(
            self.t("Un message quand Toadette s'allume, et un quand elle s'éteint.",
                   "A message when Toadette starts, and one when she stops."),
            bool(status.channel_id),
        )
        self.channel_menu(
            self.t("Salon", "Channel"),
            self.t("Où ces messages sont envoyés.", "Where these messages are sent."),
            status,
        )
        self.edit_row(
            "Messages",
            f"{self.t('Allumage', 'Start')} : {one_line(status.online_text, 300)}\n"
            f"{self.t('Arrêt', 'Stop')} : {one_line(status.offline_text, 300)}",
            forms.StatusModal,
        )
        return [self.off_button(status)] if status.channel_id else []

    def page_updates(self) -> list[ui.Button]:
        """Annonces de mise à jour."""
        updates = self.settings.updates
        self.intro(
            self.t("Les nouveautés de Toadette, annoncées à chaque mise à jour.",
                   "Toadette's new features, announced at each update."),
            bool(updates.channel_id),
        )
        self.channel_menu(
            self.t("Salon", "Channel"),
            self.t("Il reçoit tout de suite les dernières nouveautés.", "It gets the latest new features right away."),
            updates,
        )
        self.language_menu(self.t("Langue des annonces.", "Language of the announcements."), updates)
        return [self.off_button(updates)] if updates.channel_id else []

    # --- SQ et War

    def off_page(self, summary: str, hint: str, target: PollSettings) -> None:
        """Section désactivée : il suffit de choisir un salon pour l'activer."""
        self.intro(summary, False)
        self.channel_menu(self.t("Choisis un salon pour l'activer", "Pick a channel to turn it on"), hint, target)

    def reminders_summary(self, reminders: list[Reminder]) -> str:
        """« 3 par jour : 09:00, 13:00, 23:40 »."""
        if not reminders:
            return self.t("Aucun", "None")
        times = one_line(", ".join(sorted(r.time for r in reminders)), 60)
        return self.t(f"{len(reminders)} par jour : {times}", f"{len(reminders)} a day: {times}")

    def drops_summary(self, options: PollSettings) -> str:
        """Résumé du Dropped."""
        if not options.dropped:
            return self.t("Désactivé", "Off")
        window = format_duration(options.drop_window)
        if options.drop_channel_id:
            channel = self.channel(options.drop_channel_id)
            reason = self.t(f"raisons dans {channel}", f"reasons in {channel}")
        else:
            reason = self.t("sans raison demandée", "no reason asked")
        return self.t(f"Moins de {window} avant · {reason}", f"Less than {window} before · {reason}")

    def page_sq(self) -> list[ui.Button]:
        """Résumé des SQ."""
        sq = self.settings.sq
        summary = self.t(
            "Les sondages du jour tirés du planning, et un lobby avant chaque SQ.",
            "The day's polls taken from the schedule, and a lobby before each SQ.",
        )
        if sq.channel_id is None:
            self.off_page(summary, self.t(
                "Le salon où le planning est posté. Il sera vidé chaque jour.",
                "The channel where the schedule is posted. It will be emptied every day.",
            ), sq)
            return []
        self.intro(summary, True)
        self.page_row("sq_channel", f"{self.channel(sq.channel_id)} · {LANGUAGES[sq.language]}")
        upcoming = len(self.upcoming_sq())
        self.page_row("sq_planning", self.t(f"{upcoming} SQ à venir", f"{upcoming} upcoming SQs"))
        polls = self.t(f"Postés à {sq.polls_time}", f"Posted at {sq.polls_time}")
        if sq.clean_time:
            polls += self.t(f", salon vidé à {sq.clean_time}", f", channel emptied at {sq.clean_time}")
        self.page_row("sq_polls", polls)
        self.page_row("sq_lobby", self.t(
            f"Ouvert {format_duration(sq.lobby_before)} avant", f"Opened {format_duration(sq.lobby_before)} before",
        ) if sq.lobby_before else self.t("Désactivé", "Off"))
        self.page_row("sq_reminders", self.reminders_summary(sq.pings))
        self.page_row("sq_drops", self.drops_summary(sq))
        return [self.off_button(sq, self.t("Désactiver les SQ", "Turn SQs off"))]

    def upcoming_sq(self) -> list[Event]:
        """SQ pas encore commencées du planning retenu."""
        now = datetime.datetime.now().timestamp()
        return sorted((e for e in load_planning(self.settings)[1] if e.timestamp > now), key=lambda e: e.timestamp)

    def page_sq_channel(self) -> None:
        """Salon et langue des SQ."""
        sq = self.settings.sq
        self.intro(self.t("Où se passent les SQ, et dans quelle langue.", "Where SQs happen, and in which language."))
        self.channel_menu(
            self.t("Salon", "Channel"),
            self.t("Planning, sondages et lobbies. Il est vidé chaque jour.",
                   "Schedule, polls and lobbies. It is emptied every day."),
            sq,
        )
        self.language_menu(self.t("Lobbies et bouton Copier.", "Lobbies and Copy button."), sq)

    def page_sq_planning(self) -> None:
        """Auteurs du planning, et SQ à venir."""
        sq = self.settings.sq
        self.intro(self.t(
            "Toadette retient le planning posté dans le salon SQ, même une fois son message supprimé.",
            "Toadette remembers the schedule posted in the SQ channel, even once its message is deleted.",
        ))
        self.edit_row(
            self.t("✍️ Auteurs autorisés", "✍️ Allowed authors"),
            one_line(", ".join(f"`{a}`" for a in sq.planning_authors), 600) or self.t("Personne", "Nobody"),
            forms.SQPlanningModal,
        )
        events = self.upcoming_sq()
        lines = [f"`#{e.event_id}` **{e.format_type[:30]}** · <t:{e.timestamp}:f>" for e in events[:8]]
        if len(events) > 8:
            lines.append(self.t(f"-# … et {len(events) - 8} de plus", f"-# … and {len(events) - 8} more"))
        self.text(
            f"**{self.t('🗓️ SQ à venir', '🗓️ Upcoming SQs')}**\n"
            + ("\n".join(lines)
               or self.t("Aucune : attends le prochain planning.", "None: wait for the next schedule."))
        )

    def poll_toggles(self, options: PollSettings) -> None:
        """Options communes aux sondages de war et de SQ."""
        self.toggle_row(
            self.t("📎 Bouton Copier", "📎 Copy button"),
            self.t("Donne la liste des noms, facile à copier.", "Gives the list of names, easy to copy."),
            options, "copy_button",
        )
        self.toggle_row(
            "❕ Can sub",
            self.t("Les joueurs peuvent se proposer comme remplaçants.", "Players can offer to be substitutes."),
            options, "sub",
        )
        self.toggle_row(
            "✖️ Dropped",
            self.t("Signale ceux qui annulent au dernier moment.", "Shows who cancels at the last moment."),
            options, "dropped",
        )

    def page_sq_polls(self) -> None:
        """Horaires et options des sondages SQ."""
        sq = self.settings.sq
        self.intro(self.t(
            "Chaque jour, le salon est vidé, puis un sondage est posté par SQ des 24h suivantes.",
            "Every day, the channel is emptied, then one poll is posted per SQ in the next 24 hours.",
        ))
        self.edit_row(
            self.t("🕒 Horaires", "🕒 Times"),
            self.t(f"Salon vidé : **{sq.clean_time or 'jamais'}**\nSondages postés : **{sq.polls_time}**",
                   f"Channel emptied: **{sq.clean_time or 'never'}**\nPolls posted: **{sq.polls_time}**"),
            forms.SQPollsModal,
        )
        self.poll_toggles(sq)

    def page_sq_lobby(self) -> None:
        """Ouverture, suppression et inscription."""
        sq = self.settings.sq
        self.intro(self.t(
            "Un fil privé avec tous les ✅, créé s'il y en a assez pour une squad (3 en 3v3, 2 en 2v2…).",
            "A private thread with every ✅, created once there are enough for one squad (3 in 3v3, 2 in 2v2…).",
        ), bool(sq.lobby_before))
        if sq.lobby_before:
            before = format_duration(sq.lobby_before)
            opened = self.t(f"**{before}** avant", f"**{before}** before")
        else:
            opened = self.t("**jamais**", "**never**")
        url = sq.registration_url
        link = self.t(f"[lien réglé]({url})", f"[link set]({url})") if url.startswith("http") else url
        self.edit_row(
            self.t("🕒 Réglages du lobby", "🕒 Lobby settings"),
            self.t(
                f"Ouvert : {opened}\nSupprimé : **{format_duration(sq.cleanup_after)}** après le début\n"
                f"Inscription : {link or 'aucun lien'}",
                f"Opened: {opened}\nDeleted: **{format_duration(sq.cleanup_after)}** after the start\n"
                f"Registration: {link or 'no link'}",
            ),
            forms.SQLobbyModal,
        )

    def page_war(self) -> list[ui.Button]:
        """Résumé des wars."""
        war, lineup = self.settings.war, self.settings.lineup
        summary = self.t(
            "Un sondage par horaire de war chaque jour, des rappels et la line-up.",
            "One poll per war time every day, reminders and the line-up.",
        )
        if war.channel_id is None:
            self.off_page(summary, self.t("Le salon des sondages de war.", "The war polls channel."), war)
        else:
            self.intro(summary, True)
            self.page_row("war_channel", f"{self.channel(war.channel_id)} · {LANGUAGES[war.language]}")
            hours = one_line(", ".join(war.hours), 60)
            self.page_row("war_polls", self.t(
                f"{hours} · postés à {war.polls_time}", f"{hours} · posted at {war.polls_time}",
            ))
            self.page_row("war_reminders", self.reminders_summary(war.reminders))
            self.page_row("war_missing", self.t(
                f"À {war.missing_time}, s'il en manque 1 à {war.max_missing}",
                f"At {war.missing_time}, if 1 to {war.max_missing} are missing",
            ) if war.missing_time else self.t("Désactivé", "Off"))
            self.page_row("war_drops", self.drops_summary(war))
        # La line-up a son propre salon : elle marche même sans les sondages
        self.page_row("lineup", self.t(
            f"{self.channel(lineup.channel_id)} · vocal vérifié {format_duration(lineup.check_before)} avant",
            f"{self.channel(lineup.channel_id)} · voice checked {format_duration(lineup.check_before)} before",
        ) if lineup.channel_id else self.t("Désactivé", "Off"))
        return [self.off_button(war, self.t("Désactiver les wars", "Turn wars off"))] if war.channel_id else []

    def page_war_channel(self) -> None:
        """Salon et langue des wars."""
        war = self.settings.war
        self.intro(self.t(
            "Où se passent les wars, et dans quelle langue.", "Where wars happen, and in which language.",
        ))
        self.channel_menu(
            self.t("Salon", "Channel"),
            self.t("Sondages, rappels et joueurs manquants.", "Polls, reminders and missing players."),
            war,
        )
        self.language_menu(self.t("Bouton Copier et ses messages.", "Copy button and its messages."), war)

    def page_war_polls(self) -> None:
        """Horaires et options des sondages de war."""
        war = self.settings.war
        self.intro(self.t(
            "Chaque jour, un sondage est posté par war des 24h suivantes.",
            "Every day, one poll is posted per war in the next 24 hours.",
        ))
        self.edit_row(
            self.t("🕒 Horaires et titre", "🕒 Times and title"),
            self.t(
                f"Wars : **{', '.join(war.hours)}**\nSondages postés : **{war.polls_time}**\nTitre : **{war.title}**",
                f"Wars: **{', '.join(war.hours)}**\nPolls posted: **{war.polls_time}**\nTitle: **{war.title}**",
            ),
            forms.WarPollsModal,
        )
        self.poll_toggles(war)

    def page_war_missing(self) -> None:
        """Joueurs manquants."""
        war = self.settings.war
        self.intro(self.t(
            "Chaque jour, la liste des wars presque complètes, pour trouver les derniers joueurs.",
            "Every day, the list of almost full wars, to find the last players.",
        ))
        self.toggle_row(
            self.t("Message quotidien", "Daily message"),
            self.t("Seuls les ✅ comptent. Rien n'est envoyé si aucune war n'est concernée.",
                   "Only ✅ count. Nothing is sent if no war qualifies."),
            war, "missing_time", off=None, on="17:00",
        )
        self.edit_row(
            self.t("🕒 Réglages", "🕒 Settings"),
            self.t(
                f"Heure : **{war.missing_time or 'aucune'}**\nÉquipe : **{war.team_size}** joueurs\n"
                f"Signalée s'il en manque **1 à {war.max_missing}**",
                f"Time: **{war.missing_time or 'none'}**\nTeam: **{war.team_size}** players\n"
                f"Reported if **1 to {war.max_missing}** are missing",
            ),
            forms.WarMissingModal,
        )
        self.text(f"**Message**\n{quote(war.missing_text)}")

    def drops_page(self) -> None:
        """Dropped de la section ouverte."""
        options = self.poll_options()
        self.intro(self.t(
            "Un ✅ ou ❕ qui passe à ❌ peu avant le début devient ✖️ Dropped.",
            "A ✅ or ❕ who switches to ❌ shortly before the start becomes ✖️ Dropped.",
        ))
        self.toggle_row(
            "✖️ Dropped", self.t("Sinon, c'est un ❌ comme les autres.", "Otherwise, it is a ❌ like any other."),
            options, "dropped",
        )
        self.edit_row(
            self.t("🕒 Délai", "🕒 Window"),
            self.t(f"Moins de **{format_duration(options.drop_window)}** avant le début",
                   f"Less than **{format_duration(options.drop_window)}** before the start"),
            forms.DropWindowModal,
        )
        self.channel_menu(
            self.t("💬 Salon des raisons", "💬 Reasons channel"),
            self.t("Le joueur doit donner une raison, envoyée au staff ici. Sans salon, aucune raison n'est demandée.",
                   "The player must give a reason, sent to the staff here. With no channel, no reason is asked."),
            options, "drop_channel_id",
        )

    page_war_drops = drops_page
    page_sq_drops = drops_page

    def page_lineup(self) -> list[ui.Button]:
        """Line-up de war."""
        lineup = self.settings.lineup
        self.intro(
            self.t("Peu avant la war, un SUB est pingé pour chaque joueur de la line-up absent du vocal.",
                   "Shortly before the war, a SUB is pinged for each line-up player missing from voice."),
            bool(lineup.channel_id),
        )
        self.channel_menu(
            self.t("Salon", "Channel"),
            self.t("Où le staff poste la line-up (lignes LU et SUB).",
                   "Where staff post the line-up (LU and SUB lines)."),
            lineup,
        )
        self.channels_menu(
            self.t("Vocaux", "Voice channels"),
            self.t("Un joueur dans l'un de ces vocaux est présent.", "A player in one of these is present."),
            lineup, "voice_ids", VOICE_CHANNELS,
        )
        self.edit_row(
            self.t("🕒 Réglages", "🕒 Settings"),
            self.t(
                f"Vérification : **{format_duration(lineup.check_before)}** avant\n"
                f"Heure par défaut : **{lineup.default_time or 'aucune'}**",
                f"Check: **{format_duration(lineup.check_before)}** before\n"
                f"Default time: **{lineup.default_time or 'none'}**",
            ),
            forms.LineupModal,
        )
        self.text(f"**Message**\n{quote(lineup.text)}")
        return [self.off_button(lineup)] if lineup.channel_id else []

    # --- Rappels (quotidiens et libres)

    def reminder_list(self) -> list:
        """Rappels de la page ouverte (Reminder ou CustomReminder, aucun hors des pages de rappels)."""
        if self.page == "reminders":
            return self.settings.reminders
        return self.daily_reminders() if self.page in ("sq_reminders", "war_reminders") else []

    def reminders_page(self) -> list[ui.Button]:
        """Liste des rappels, cinq par page."""
        daily = self.page != "reminders"
        reminders = sorted(self.reminder_list(), key=lambda r: r.time if daily else r.next_at)
        if not daily:
            self.intro(self.t(
                "N'importe quel message, au jour et à l'heure de ton choix, répété ou non.",
                "Any message, on the day and time of your choice, repeated or not.",
            ))
        elif self.page == "sq_reminders":
            self.intro(self.t(
                "Envoyés chaque jour dans le salon SQ, seulement s'il reste une SQ à venir.",
                "Sent every day in the SQ channel, only if an SQ is still to come.",
            ))
        else:
            self.intro(self.t("Envoyés chaque jour dans le salon des wars.", "Sent every day in the war channel."))

        last = max(0, (len(reminders) - 1) // PER_PAGE)
        self.list_page = min(self.list_page, last)
        shown = reminders[self.list_page * PER_PAGE:][:PER_PAGE]
        for r in shown:
            if isinstance(r, CustomReminder):
                title = f"<t:{r.next_at}:f>"
                detail = f"<#{r.channel_id}> · {repeat_text(r, self.lang)}\n"
            else:
                title, detail = r.time, ""
            self.row(title, f"{detail}-# {one_line(r.text, 120)}", Action(self.t("Ouvrir", "Open"), self.pick(r)))
        if not shown:
            self.text(self.t("*Aucun rappel pour l'instant.*", "*No reminder yet.*"))

        modal = forms.DailyReminderModal if daily else forms.ReminderModal
        buttons: list[ui.Button] = [Action(
            self.t("➕ Ajouter", "➕ Add"), self.form(modal), ButtonStyle.success,
            disabled=len(reminders) >= MAX_REMINDERS,
        )]
        if last:
            buttons += [
                Action("◀", self.turn(-1), disabled=self.list_page == 0),
                Action(f"{self.list_page + 1} / {last + 1}", self.turn(0), disabled=True),
                Action("▶", self.turn(1), disabled=self.list_page == last),
            ]
        return buttons

    page_reminders = reminders_page
    page_sq_reminders = reminders_page
    page_war_reminders = reminders_page

    def pick(self, reminder: Reminder | CustomReminder) -> Run:
        """Action : ouvrir un rappel."""
        async def run(interaction: discord.Interaction) -> None:
            self.reminder = reminder
            await self.refresh(interaction)
        return run

    def turn(self, step: int) -> Run:
        """Action : page suivante ou précédente de la liste."""
        async def run(interaction: discord.Interaction) -> None:
            self.list_page = max(0, self.list_page + step)
            await self.refresh(interaction)
        return run

    def reminder_page(self, reminder: Reminder | CustomReminder) -> list[ui.Button]:
        """Un rappel en entier, à modifier ou supprimer."""
        async def delete(interaction: discord.Interaction) -> None:
            reminders = self.reminder_list()
            reminders[:] = [r for r in reminders if r is not reminder]
            self.reminder = None
            await self.save(interaction, self.settings)

        modal: Callable[..., ui.Modal]
        if isinstance(reminder, CustomReminder):
            modal = forms.ReminderModal
            details = (
                f"📅 <t:{reminder.next_at}:F> (<t:{reminder.next_at}:R>)\n"
                f"🔁 {repeat_text(reminder, self.lang).capitalize()}\n📍 <#{reminder.channel_id}>"
            )
        else:
            modal = forms.DailyReminderModal
            details = self.t(f"📅 Tous les jours à **{reminder.time}**", f"📅 Every day at **{reminder.time}**")
        self.text(f"-# {self.name(self.page)} ›\n## {self.t('Rappel', 'Reminder')}\n{details}")
        self.line()
        self.text(quote(reminder.text, 2000))
        return [
            Action(self.t("✏️ Modifier", "✏️ Edit"), self.form(modal, reminder), ButtonStyle.primary),
            Action(self.t("🗑️ Supprimer", "🗑️ Delete"), delete, ButtonStyle.danger),
        ]

    # --- Nettoyage

    def page_purge(self) -> None:
        """Salons vidés chaque jour."""
        purge = self.settings.purge
        self.intro(
            self.t("Vide des salons chaque jour. Les messages épinglés sont gardés.",
                   "Empties channels every day. Pinned messages are kept."),
            bool(purge.channel_ids and purge.time),
        )
        self.channels_menu(
            self.t("Salons à vider", "Channels to empty"),
            self.t("Le salon SQ a déjà son propre vidage, dans SQ → Sondages.",
                   "The SQ channel already has its own cleanup, in SQ → Polls."),
            purge, "channel_ids", TEXT_CHANNELS,
        )
        self.edit_row(
            self.t("🕒 Heure", "🕒 Time"),
            self.t(f"Chaque jour à **{purge.time}**", f"Every day at **{purge.time}**")
            if purge.time else self.t("Désactivé", "Off"),
            forms.PurgeTimeModal,
        )


async def after_change(settings: GuildSettings, page: str) -> None:
    """Effets immédiats d'un changement : sondages manquants, boutons, annonce de mise à jour."""
    if page in ("general", "updates"):
        # Salon des mises à jour choisi : il reçoit tout de suite la dernière version
        await announce_to(settings)
    elif page in ("war", "war_channel", "war_polls"):
        await post_war_polls(settings)
    elif page in ("sq", "sq_channel", "sq_planning", "sq_polls"):
        await post_sq_polls(settings)
