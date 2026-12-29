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
from .i18n import language_label, languages, resolve, t
from .reminders import MAX_REMINDERS, repeat_text
from .settings import (
    CustomReminder,
    GuildSettings,
    PollSettings,
    Reminder,
    get_settings,
    save_settings,
)
from .sq import load_planning, post_sq_polls
from .state import Event
from .text import discord_language, guild_language, lineup_text, reminder_text, status_text
from .timeutil import format_duration, zone
from .updates import announce_to
from .war import post_war_polls

PER_PAGE = 5  # Rappels affichés par page
MENU_SIZE = 25  # Choix par menu, limite de Discord
# Discord n'accepte plus de réponse 15 min après un clic : le panneau se ferme juste avant
TIMEOUT = 14 * 60
VOICE_CHANNELS = [discord.ChannelType.voice, discord.ChannelType.stage_voice]

# page -> (page parente, emoji). Son nom est la clé page.<page> des fichiers de langue
PAGES: dict[str, tuple[str | None, str]] = {
    "home": (None, "🏠"),
    "general": ("home", "⚙️"),
    "language": ("general", "🌐"),
    "status": ("general", "💬"),
    "updates": ("general", "🆕"),
    "sq": ("home", "🎮"),
    "sq_channel": ("sq", "📍"),
    "sq_planning": ("sq", "📅"),
    "sq_polls": ("sq", "📊"),
    "sq_lobby": ("sq", "🚪"),
    "sq_reminders": ("sq", "⏰"),
    "sq_drops": ("sq", "✖️"),
    "war": ("home", "⚔️"),
    "war_channel": ("war", "📍"),
    "war_polls": ("war", "📊"),
    "war_reminders": ("war", "⏰"),
    "war_missing": ("war", "👥"),
    "war_drops": ("war", "✖️"),
    "lineup": ("war", "📋"),
    "reminders": ("home", "⏰"),
    "purge": ("home", "🧹"),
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
        self.list_page = 0  # Page de la liste de rappels ou de langues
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

    def t(self, key: str, **values: Any) -> str:
        """Texte (clé de traduction) dans la langue de la personne."""
        return t(self.lang, key, **values)

    def name(self, page: str) -> str:
        """Nom d'une page, avec son emoji."""
        return f"{PAGES[page][1]} {self.t(f'page.{page}')}"

    def channel(self, channel_id: int | None) -> str:
        """Mention du salon, ou « aucun »."""
        return f"<#{channel_id}>" if channel_id else self.t("panel.no_channel")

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
        self.add_item(ui.TextDisplay(self.t("panel.closed")))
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
        self.row(title, detail, Action(self.t("button.edit"), self.form(modal), ButtonStyle.primary))

    def page_row(self, page: str, detail: str, title: str | None = None, label: str | None = None) -> None:
        """Ligne avec un bouton qui ouvre une autre page."""
        self.row(title or self.name(page), detail, Action(label or self.t("button.open"), self.go(page)))

    def toggle_row(
        self, title: str, detail: str, target: Any, attribute: str, off: Any = False, on: Any = True
    ) -> None:
        """Ligne avec un interrupteur : vert si activé, gris sinon."""
        active = getattr(target, attribute) != off
        self.row(title, f"-# {detail}", Action(
            self.t("button.on" if active else "button.off"),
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
            placeholder=self.t("menu.channel.placeholder"),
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
            placeholder=self.t("menu.channels.placeholder"),
        )))

    def intro(self, summary: str, active: bool | None = None) -> None:
        """Titre de la page (avec le chemin et l'état) et une phrase d'explication."""
        parent = PAGES[self.page][0]
        path = f"-# {self.name(parent)} ›\n" if parent not in (None, "home") else ""
        state = "" if active is None else f"\n{self.t('panel.state_on' if active else 'panel.state_off')}"
        self.text(f"{path}## {self.name(self.page)}{state}\n{summary}")
        self.line()

    def off_button(self, target: Any, label: str = "button.turn_off") -> ui.Button:
        """Bouton rouge : retire le salon, ce qui désactive la fonction."""
        return Action(self.t(label), self.change(target, "channel_id", None), ButtonStyle.danger)

    def pager(self, last: int) -> list[ui.Button]:
        """Boutons ◀ 1 / 3 ▶ (aucun s'il n'y a qu'une page). last : numéro de la dernière page, depuis 0."""
        if not last:
            return []
        return [
            Action("◀", self.turn(-1), disabled=self.list_page == 0),
            Action(f"{self.list_page + 1} / {last + 1}", self.turn(0), disabled=True),
            Action("▶", self.turn(1), disabled=self.list_page == last),
        ]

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
            buttons = [Action(self.t("button.back"), self.go(back)), *buttons]
        self.line()
        if buttons:
            self.box.add_item(ui.ActionRow(*buttons))

        async def navigate(interaction: discord.Interaction, page: str) -> None:
            await self.go(page)(interaction)

        self.box.add_item(ui.ActionRow(Menu(navigate, placeholder=self.t("menu.go.placeholder"), options=[
            discord.SelectOption(
                label=self.t(f"page.{page}"), emoji=PAGES[page][1], value=page, default=page == self.section
            )
            for page in ("home", *SECTIONS)
        ])))
        self.add_item(self.box)

    # --- Accueil et général

    def page_home(self) -> None:
        """État de chaque section."""
        s = self.settings
        title = self.t("panel.home.title")
        if client.user is not None:
            self.box.add_item(ui.Section(
                ui.TextDisplay(title), accessory=ui.Thumbnail(client.user.display_avatar.url)
            ))
        else:
            self.text(title)
        self.line()

        details: dict[str, tuple[bool | None, str]] = {
            "general": (None, self.now()),
            "sq": (bool(s.sq.channel_id), self.t(
                "panel.home.sq", channel=self.channel(s.sq.channel_id), time=s.sq.polls_time,
            )),
            "war": (
                bool(s.war.channel_id),
                f"{self.channel(s.war.channel_id)} · {one_line(', '.join(s.war.hours), 60)}",
            ),
            "reminders": (bool(s.reminders), self.t(
                "panel.home.reminders", count=len(s.reminders), when=f"<t:{s.reminders[0].next_at}:R>",
            ) if s.reminders else ""),
            "purge": (bool(s.purge.channel_ids and s.purge.time), self.t(
                "panel.home.purge", count=len(s.purge.channel_ids), time=s.purge.time,
            )),
        }
        for page in SECTIONS:
            active, detail = details[page]
            dot = "" if active is None else "🟢 " if active else "⚪ "
            if active is False:
                detail = self.t("panel.home.no_reminder" if page == "reminders" else "panel.off")
            self.page_row(page, detail, title=f"{dot}{self.name(page)}", label=self.t("button.set_up"))

    def now(self) -> str:
        """Fuseau du serveur et heure qu'il y est."""
        zone_name = self.settings.timezone
        return self.t("panel.general.now", timezone=zone_name, time=f"{datetime.datetime.now(zone(zone_name)):%H:%M}")

    def page_general(self) -> None:
        """Fuseau, langue, messages d'allumage, annonces."""
        s = self.settings
        self.intro(self.t("panel.general.intro"))
        self.edit_row(
            self.t("panel.general.timezone"),
            f"{self.now()}\n{self.t('panel.general.timezone_note')}",
            forms.TimezoneModal,
        )
        self.page_row("language", self.language_state())
        off = self.t("panel.off")
        self.page_row("status", self.channel(s.status.channel_id) if s.status.channel_id else off)
        self.page_row("updates", self.channel(s.updates.channel_id) if s.updates.channel_id else off)

    def language_state(self) -> str:
        """Langue du serveur : choisie, ou automatique (celle de Discord)."""
        label = language_label(guild_language(self.settings), self.lang)
        return label if self.settings.language else self.t("panel.language.auto", language=label)

    def page_language(self) -> list[ui.Button]:
        """Langue des messages publics. 25 choix par menu : plusieurs pages s'il y a plus de langues."""
        self.intro(self.t("panel.language.intro"))
        automatic = language_label(discord_language(self.guild.id), self.lang)
        choices = [("auto", self.t("panel.language.auto", language=automatic))]
        choices += [(code, language_label(code, self.lang)) for code in languages()]
        last = (len(choices) - 1) // MENU_SIZE
        self.list_page = min(self.list_page, last)
        chosen = resolve(self.settings.language) if self.settings.language else "auto"

        async def picked(interaction: discord.Interaction, value: str) -> None:
            await self.change(self.settings, "language", None if value == "auto" else value)(interaction)

        self.text(f"**{self.t('panel.language.title')}**\n-# {self.t('panel.language.hint')}")
        self.box.add_item(ui.ActionRow(Menu(picked, placeholder=self.language_state()[:150], options=[
            discord.SelectOption(label=label[:100], value=code, default=code == chosen)
            for code, label in choices[self.list_page * MENU_SIZE:][:MENU_SIZE]
        ])))
        return self.pager(last)

    def page_status(self) -> list[ui.Button]:
        """Messages d'allumage et d'arrêt."""
        settings = self.settings
        status = settings.status
        self.intro(self.t("panel.status.intro"), bool(status.channel_id))
        self.channel_menu(self.t("panel.channel"), self.t("panel.status.hint"), status)
        self.edit_row(
            self.t("panel.messages"),
            self.t(
                "panel.status.texts", online=one_line(status_text(settings, True), 300),
                offline=one_line(status_text(settings, False), 300),
            ),
            forms.StatusModal,
        )
        return [self.off_button(status)] if status.channel_id else []

    def page_updates(self) -> list[ui.Button]:
        """Annonces de mise à jour."""
        updates = self.settings.updates
        self.intro(self.t("panel.updates.intro"), bool(updates.channel_id))
        self.channel_menu(self.t("panel.channel"), self.t("panel.updates.hint"), updates)
        return [self.off_button(updates)] if updates.channel_id else []

    # --- SQ et War

    def off_page(self, summary: str, hint: str, target: PollSettings) -> None:
        """Section désactivée : il suffit de choisir un salon pour l'activer."""
        self.intro(summary, False)
        self.channel_menu(self.t("panel.pick_to_enable"), hint, target)

    def duration(self, minutes: int) -> str:
        """Durée dans la langue de la personne."""
        return format_duration(minutes, self.lang)

    def reminders_summary(self, reminders: list[Reminder]) -> str:
        """« 3 par jour : 09:00, 13:00, 23:40 »."""
        if not reminders:
            return self.t("panel.reminders.none")
        times = one_line(", ".join(sorted(r.time for r in reminders)), 60)
        return self.t("panel.reminders.summary", count=len(reminders), times=times)

    def drops_summary(self, options: PollSettings) -> str:
        """Résumé du Dropped."""
        if not options.dropped:
            return self.t("panel.off")
        window = self.duration(options.drop_window)
        if options.drop_channel_id:
            return self.t("panel.drops.summary", window=window, channel=self.channel(options.drop_channel_id))
        return self.t("panel.drops.summary_no_reason", window=window)

    def page_sq(self) -> list[ui.Button]:
        """Résumé des SQ."""
        sq = self.settings.sq
        summary = self.t("panel.sq.intro")
        if sq.channel_id is None:
            self.off_page(summary, self.t("panel.sq.off_hint"), sq)
            return []
        self.intro(summary, True)
        self.page_row("sq_channel", self.channel(sq.channel_id))
        self.page_row("sq_planning", self.t("panel.sq.upcoming", count=len(self.upcoming_sq())))
        self.page_row(
            "sq_polls",
            self.t("panel.sq.polls_clean", time=sq.polls_time, clean=sq.clean_time)
            if sq.clean_time else self.t("panel.sq.polls", time=sq.polls_time),
        )
        self.page_row(
            "sq_lobby",
            self.t("panel.sq.lobby", before=self.duration(sq.lobby_before))
            if sq.lobby_before else self.t("panel.off"),
        )
        self.page_row("sq_reminders", self.reminders_summary(sq.pings))
        self.page_row("sq_drops", self.drops_summary(sq))
        return [self.off_button(sq, "button.turn_off_sq")]

    def upcoming_sq(self) -> list[Event]:
        """SQ pas encore commencées du planning retenu."""
        now = datetime.datetime.now().timestamp()
        return sorted((e for e in load_planning(self.settings)[1] if e.timestamp > now), key=lambda e: e.timestamp)

    def page_sq_channel(self) -> None:
        """Salon des SQ."""
        self.intro(self.t("panel.sq_channel.intro"))
        self.channel_menu(self.t("panel.channel"), self.t("panel.sq_channel.hint"), self.settings.sq)

    def page_sq_planning(self) -> None:
        """Auteurs du planning, et SQ à venir."""
        sq = self.settings.sq
        self.intro(self.t("panel.planning.intro"))
        self.edit_row(
            self.t("panel.planning.authors"),
            one_line(", ".join(f"`{a}`" for a in sq.planning_authors), 600) or self.t("panel.planning.nobody"),
            forms.SQPlanningModal,
        )
        events = self.upcoming_sq()
        lines = [f"`#{e.event_id}` **{e.format_type[:30]}** · <t:{e.timestamp}:f>" for e in events[:8]]
        if len(events) > 8:
            lines.append(self.t("panel.planning.more", count=len(events) - 8))
        self.text("\n".join([
            f"**{self.t('panel.planning.upcoming')}**", *(lines or [self.t("panel.planning.empty")]),
        ]))

    def poll_toggles(self, options: PollSettings) -> None:
        """Options communes aux sondages de war et de SQ."""
        self.toggle_row(self.t("panel.polls.copy"), self.t("panel.polls.copy_hint"), options, "copy_button")
        self.toggle_row(f"❕ {self.t('vote.sub')}", self.t("panel.polls.sub_hint"), options, "sub")
        self.toggle_row(f"✖️ {self.t('vote.dropped')}", self.t("panel.polls.dropped_hint"), options, "dropped")

    def page_sq_polls(self) -> None:
        """Horaires et options des sondages SQ."""
        sq = self.settings.sq
        self.intro(self.t("panel.sq_polls.intro"))
        self.edit_row(
            self.t("panel.sq_polls.times"),
            self.t("panel.sq_polls.detail", clean=sq.clean_time, time=sq.polls_time)
            if sq.clean_time else self.t("panel.sq_polls.detail_never", time=sq.polls_time),
            forms.SQPollsModal,
        )
        self.poll_toggles(sq)

    def page_sq_lobby(self) -> None:
        """Ouverture, suppression et inscription."""
        sq = self.settings.sq
        self.intro(self.t("panel.lobby.intro"), bool(sq.lobby_before))
        if sq.lobby_before:
            opened = self.t("panel.lobby.opened", before=self.duration(sq.lobby_before))
        else:
            opened = self.t("panel.lobby.never")
        url = sq.registration_url
        if not url:
            link = self.t("panel.lobby.no_link")
        else:
            link = self.t("panel.lobby.link" if url.startswith("http") else "panel.lobby.link_text", url=url)
        deleted = self.t("panel.lobby.deleted", after=self.duration(sq.cleanup_after))
        self.edit_row(self.t("panel.lobby.settings"), "\n".join([opened, deleted, link]), forms.SQLobbyModal)

    def page_war(self) -> list[ui.Button]:
        """Résumé des wars."""
        war, lineup = self.settings.war, self.settings.lineup
        summary, off = self.t("panel.war.intro"), self.t("panel.off")
        if war.channel_id is None:
            self.off_page(summary, self.t("panel.war.off_hint"), war)
        else:
            self.intro(summary, True)
            self.page_row("war_channel", self.channel(war.channel_id))
            self.page_row("war_polls", self.t(
                "panel.war.polls", times=one_line(", ".join(war.hours), 60), time=war.polls_time,
            ))
            self.page_row("war_reminders", self.reminders_summary(war.reminders))
            self.page_row(
                "war_missing",
                self.t("panel.war.missing", time=war.missing_time, max=war.max_missing) if war.missing_time else off,
            )
            self.page_row("war_drops", self.drops_summary(war))
        # La line-up a son propre salon : elle marche même sans les sondages
        self.page_row("lineup", self.t(
            "panel.war.lineup", channel=self.channel(lineup.channel_id), before=self.duration(lineup.check_before),
        ) if lineup.channel_id else off)
        return [self.off_button(war, "button.turn_off_war")] if war.channel_id else []

    def page_war_channel(self) -> None:
        """Salon des wars."""
        self.intro(self.t("panel.war_channel.intro"))
        self.channel_menu(self.t("panel.channel"), self.t("panel.war_channel.hint"), self.settings.war)

    def page_war_polls(self) -> None:
        """Horaires et options des sondages de war."""
        war = self.settings.war
        self.intro(self.t("panel.war_polls.intro"))
        self.edit_row(
            self.t("panel.war_polls.times"),
            self.t("panel.war_polls.detail", times=", ".join(war.hours), time=war.polls_time, title=war.title),
            forms.WarPollsModal,
        )
        self.poll_toggles(war)

    def page_war_missing(self) -> None:
        """Joueurs manquants."""
        war = self.settings.war
        self.intro(self.t("panel.missing.intro"))
        self.toggle_row(
            self.t("panel.missing.toggle"), self.t("panel.missing.toggle_hint"),
            war, "missing_time", off=None, on="17:00",
        )
        self.edit_row(
            self.t("panel.settings"),
            "\n".join([
                self.t("panel.missing.time", time=war.missing_time)
                if war.missing_time else self.t("panel.missing.no_time"),
                self.t("panel.missing.team", count=war.team_size),
                self.t("panel.missing.max", max=war.max_missing),
            ]),
            forms.WarMissingModal,
        )
        self.text(f"**{self.t('panel.message')}**\n{quote(war.missing_text)}")

    def drops_page(self) -> None:
        """Dropped de la section ouverte."""
        options = self.poll_options()
        self.intro(self.t("panel.drops.intro"))
        self.toggle_row(f"✖️ {self.t('vote.dropped')}", self.t("panel.drops.toggle"), options, "dropped")
        self.edit_row(
            self.t("panel.drops.window"),
            self.t("panel.drops.window_detail", window=self.duration(options.drop_window)),
            forms.DropWindowModal,
        )
        self.channel_menu(
            self.t("panel.drops.channel"), self.t("panel.drops.channel_hint"), options, "drop_channel_id",
        )

    page_war_drops = drops_page
    page_sq_drops = drops_page

    def page_lineup(self) -> list[ui.Button]:
        """Line-up de war."""
        lineup = self.settings.lineup
        self.intro(self.t("panel.lineup.intro"), bool(lineup.channel_id))
        self.channel_menu(self.t("panel.channel"), self.t("panel.lineup.hint"), lineup)
        self.channels_menu(
            self.t("panel.lineup.voices"), self.t("panel.lineup.voices_hint"), lineup, "voice_ids", VOICE_CHANNELS,
        )
        self.edit_row(
            self.t("panel.settings"),
            "\n".join([
                self.t("panel.lineup.check", before=self.duration(lineup.check_before)),
                self.t("panel.lineup.default", time=lineup.default_time)
                if lineup.default_time else self.t("panel.lineup.no_default"),
            ]),
            forms.LineupModal,
        )
        self.text(f"**{self.t('panel.message')}**\n{quote(lineup_text(self.settings))}")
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
            self.intro(self.t("panel.reminders.intro"))
        elif self.page == "sq_reminders":
            self.intro(self.t("panel.reminders.intro_sq"))
        else:
            self.intro(self.t("panel.reminders.intro_war"))

        last = max(0, (len(reminders) - 1) // PER_PAGE)
        self.list_page = min(self.list_page, last)
        shown = reminders[self.list_page * PER_PAGE:][:PER_PAGE]
        for r in shown:
            if isinstance(r, CustomReminder):
                title = f"<t:{r.next_at}:f>"
                detail = f"<#{r.channel_id}> · {repeat_text(r, self.lang)}\n"
            else:
                title, detail = r.time, ""
            self.row(title, f"{detail}-# {one_line(self.reminder_content(r), 120)}", Action(
                self.t("button.open"), self.pick(r),
            ))
        if not shown:
            self.text(self.t("panel.reminders.empty"))

        modal = forms.DailyReminderModal if daily else forms.ReminderModal
        return [
            Action(
                self.t("button.add"), self.form(modal), ButtonStyle.success,
                disabled=len(reminders) >= MAX_REMINDERS,
            ),
            *self.pager(last),
        ]

    page_reminders = reminders_page
    page_sq_reminders = reminders_page
    page_war_reminders = reminders_page

    def reminder_content(self, reminder: Reminder | CustomReminder) -> str:
        """Message du rappel, tel qu'il sera envoyé."""
        return reminder_text(self.settings, reminder) if isinstance(reminder, Reminder) else reminder.text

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
            details = self.t("panel.reminder.daily", time=reminder.time)
        self.text(f"-# {self.name(self.page)} ›\n## {self.t('panel.reminder.title')}\n{details}")
        self.line()
        self.text(quote(self.reminder_content(reminder), 2000))
        return [
            Action(self.t("button.edit_reminder"), self.form(modal, reminder), ButtonStyle.primary),
            Action(self.t("button.delete"), delete, ButtonStyle.danger),
        ]

    # --- Nettoyage

    def page_purge(self) -> None:
        """Salons vidés chaque jour."""
        purge = self.settings.purge
        self.intro(self.t("panel.purge.intro"), bool(purge.channel_ids and purge.time))
        self.channels_menu(
            self.t("panel.purge.channels"), self.t("panel.purge.hint"), purge, "channel_ids", TEXT_CHANNELS,
        )
        self.edit_row(
            self.t("panel.purge.time"),
            self.t("panel.purge.daily", time=purge.time) if purge.time else self.t("panel.off"),
            forms.PurgeTimeModal,
        )


async def after_change(settings: GuildSettings, page: str) -> None:
    """Effets immédiats d'un changement : sondages manquants, boutons, annonce de mise à jour."""
    if page == "language":
        # Boutons et catégories des sondages déjà postés
        await post_war_polls(settings)
        await post_sq_polls(settings)
    elif page in ("general", "updates"):
        # Salon des mises à jour choisi : il reçoit tout de suite la dernière version
        await announce_to(settings)
    elif page in ("war", "war_channel", "war_polls"):
        await post_war_polls(settings)
    elif page in ("sq", "sq_channel", "sq_planning", "sq_polls"):
        await post_sq_polls(settings)
