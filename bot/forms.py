"""Formulaires de /toadette config, ouverts par les boutons du panneau (panel.py).

Une valeur refusée n'enregistre rien : la personne reçoit une explication, le panneau
ne change pas.
"""
from __future__ import annotations

import datetime
from typing import TYPE_CHECKING

import discord

from .reminders import (
    MAX_REMINDERS,
    change_timezone,
    parse_repeat,
    parse_start,
    put_reminder,
    repeat_text,
)
from .i18n import t
from .settings import CustomReminder, Reminder
from .text import guild_language, lineup_text, mentions_to_names, reminder_text, resolve_mentions, status_text
from .timeutil import format_duration, is_timezone, parse_duration, parse_time, parse_times, zone

if TYPE_CHECKING:
    from .panel import ConfigPanel

# Salons textuels classiques et salons d'annonces (Discord les traite pareil pour écrire)
TEXT_CHANNELS = [discord.ChannelType.text, discord.ChannelType.news]
PARAGRAPH = discord.TextStyle.paragraph


class FormError(ValueError):
    """Valeur refusée : le message est montré à la personne."""


class PanelModal(discord.ui.Modal):
    """Formulaire lié au panneau. apply() vérifie puis modifie les réglages."""

    def __init__(self, panel: ConfigPanel, title: str) -> None:
        super().__init__(title=panel.t(title)[:45])
        self.panel = panel
        self.t = panel.t
        self.settings = panel.settings

    def field(self, label: str, default: str, hint: str | None = None, **kwargs) -> discord.ui.TextInput:
        """Ajoute un champ prérempli, avec une explication sous son nom (label et hint : clés de traduction)."""
        # Discord refuse un texte prérempli plus long que la limite du champ
        item: discord.ui.TextInput = discord.ui.TextInput(default=default[:kwargs.get("max_length", 4000)], **kwargs)
        self.add_item(discord.ui.Label(text=self.t(label)[:45], description=hint and self.t(hint)[:100], component=item))
        return item

    def time_of(self, item: discord.ui.TextInput) -> str:
        """Heure saisie, "HH:MM"."""
        try:
            return parse_time(item.value)
        except ValueError as e:
            raise FormError(self.t("error.time", value=item.value)) from e

    def duration_of(self, item: discord.ui.TextInput) -> int:
        """Durée saisie, en minutes."""
        try:
            return parse_duration(item.value, self.panel.lang)
        except ValueError as e:
            raise FormError(self.t("error.duration", value=item.value)) from e

    def text_of(self, item: discord.ui.TextInput) -> str:
        """Message saisi, avec les "@Rôle" transformés en vraies mentions."""
        text = resolve_mentions(self.panel.guild, item.value.strip())
        if not text:
            raise FormError(self.t("error.empty"))
        return text

    def text_or_default(self, item: discord.ui.TextInput, key: str) -> str | None:
        """Message saisi, ou None s'il est resté le message par défaut (il suit alors la langue du serveur)."""
        text = self.text_of(item)
        return None if text == t(guild_language(self.settings), key) else text

    def readable(self, text: str) -> str:
        """Message à modifier : les mentions de rôles redeviennent "@Rôle"."""
        return mentions_to_names(self.panel.guild, text)

    def apply(self) -> None:
        """Vérifie tout, puis modifie self.settings. FormError si une valeur est refusée."""
        raise NotImplementedError

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            self.apply()
        except FormError as e:
            await interaction.response.send_message(f"⚠️ {e}", ephemeral=True)
            return
        await self.panel.save(interaction, self.settings)


# --- Général ------------------------------------------------------------------

class TimezoneModal(PanelModal):
    """Fuseau horaire du serveur."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.timezone.title")
        self.tz = self.field(
            "form.timezone.label", self.settings.timezone, "form.timezone.hint", max_length=64,
        )

    def apply(self) -> None:
        name = self.tz.value.strip()
        if not is_timezone(name):
            raise FormError(self.t("error.timezone", value=name))
        change_timezone(self.settings, name)


class StatusModal(PanelModal):
    """Textes envoyés quand le bot s'allume et quand il s'éteint."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.status.title")
        self.online = self.field(
            "form.status.online.label", self.readable(status_text(self.settings, True)),
            style=PARAGRAPH, max_length=1500,
        )
        self.offline = self.field(
            "form.status.offline.label", self.readable(status_text(self.settings, False)),
            style=PARAGRAPH, max_length=1500,
        )

    def apply(self) -> None:
        online = self.text_or_default(self.online, "default.online")
        offline = self.text_or_default(self.offline, "default.offline")
        self.settings.status.online_text, self.settings.status.offline_text = online, offline


# --- SQ -----------------------------------------------------------------------

class SQPlanningModal(PanelModal):
    """Qui peut poster le planning."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.planning.title")
        self.authors = self.field(
            "form.planning.label",
            "\n".join(self.settings.sq.planning_authors),
            "form.planning.hint",
            style=PARAGRAPH, required=False, max_length=1000,
        )

    def apply(self) -> None:
        self.settings.sq.planning_authors = [a.strip() for a in self.authors.value.splitlines() if a.strip()]


class SQPollsModal(PanelModal):
    """Heures du vidage du salon et des sondages SQ."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.sq_polls.title")
        sq = self.settings.sq
        self.clean = self.field(
            "form.sq_polls.clean.label", sq.clean_time or "",
            "form.sq_polls.clean.hint", required=False, max_length=8,
        )
        self.polls = self.field(
            "form.polls_time.label", sq.polls_time,
            "form.sq_polls.polls.hint", max_length=8,
        )

    def apply(self) -> None:
        clean = self.time_of(self.clean) if self.clean.value.strip() else None
        polls = self.time_of(self.polls)
        self.settings.sq.clean_time, self.settings.sq.polls_time = clean, polls


class SQLobbyModal(PanelModal):
    """Ouverture et suppression du lobby, lien d'inscription."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.lobby.title")
        sq = self.settings.sq
        self.before = self.field(
            "form.lobby.before.label", format_duration(sq.lobby_before, panel.lang),
            "form.lobby.before.hint", max_length=16,
        )
        self.after = self.field(
            "form.lobby.after.label", format_duration(sq.cleanup_after, panel.lang),
            "form.lobby.after.hint", max_length=16,
        )
        self.url = self.field(
            "form.lobby.url.label", sq.registration_url,
            "form.lobby.url.hint",
            required=False, max_length=200,
        )

    def apply(self) -> None:
        before, after = self.duration_of(self.before), self.duration_of(self.after)
        sq = self.settings.sq
        sq.lobby_before, sq.cleanup_after, sq.registration_url = before, after, self.url.value.strip()


# --- War ----------------------------------------------------------------------

class WarPollsModal(PanelModal):
    """Horaires des wars, heure des sondages, titre."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.war_polls.title")
        war = self.settings.war
        self.hours = self.field(
            "form.war_polls.times.label", " ".join(war.hours),
            "form.war_polls.times.hint", max_length=200,
        )
        self.polls = self.field(
            "form.polls_time.label", war.polls_time, "form.war_polls.polls.hint",
            max_length=8,
        )
        self.poll_title = self.field(
            "form.war_polls.name.label", war.title,
            "form.war_polls.name.hint", max_length=50,
        )

    def apply(self) -> None:
        try:
            hours = parse_times(self.hours.value)
        except ValueError as e:
            raise FormError(self.t("error.times", value=self.hours.value)) from e
        polls = self.time_of(self.polls)
        war = self.settings.war
        war.hours, war.polls_time, war.title = hours, polls, self.poll_title.value.strip() or "War"


class WarMissingModal(PanelModal):
    """Message des joueurs manquants."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.missing.title")
        war = self.settings.war
        self.time = self.field(
            "form.time.label", war.missing_time or "", "form.missing.time.hint", required=False, max_length=8,
        )
        self.team = self.field("form.missing.team.label", str(war.team_size), max_length=2)
        self.max = self.field(
            "form.missing.max.label", str(war.max_missing),
            "form.missing.max.hint", max_length=2,
        )
        self.text = self.field(
            "form.message.label", self.readable(war.missing_text), "form.missing.text.hint",
            style=PARAGRAPH, max_length=1500,
        )

    def apply(self) -> None:
        time_value = self.time_of(self.time) if self.time.value.strip() else None
        try:
            team, most = int(self.team.value), int(self.max.value)
        except ValueError:
            team = most = 0
        if team < 1 or most < 1:
            raise FormError(self.t("error.numbers"))
        text = self.text_of(self.text)
        war = self.settings.war
        war.missing_time, war.team_size, war.max_missing, war.missing_text = time_value, team, most, text


class LineupModal(PanelModal):
    """Délai de vérification, heure par défaut et message de la line-up."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.lineup.title")
        lineup = self.settings.lineup
        self.before = self.field(
            "form.lineup.before.label", format_duration(lineup.check_before, panel.lang),
            "form.lineup.before.hint", max_length=16,
        )
        self.default = self.field(
            "form.lineup.default.label", lineup.default_time or "", "form.lineup.default.hint",
            required=False, max_length=8,
        )
        self.text = self.field(
            "form.message.label", self.readable(lineup_text(self.settings)), "form.lineup.text.hint",
            style=PARAGRAPH, max_length=1500,
        )

    def apply(self) -> None:
        before = self.duration_of(self.before)
        if before < 1:
            raise FormError(self.t("error.delay"))
        default = self.time_of(self.default) if self.default.value.strip() else None
        text = self.text_or_default(self.text, "default.lineup")
        lineup = self.settings.lineup
        lineup.check_before, lineup.default_time, lineup.text = before, default, text


# --- Communs aux wars et aux SQ -----------------------------------------------

class DropWindowModal(PanelModal):
    """Délai du Dropped de la section ouverte."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.drop.title")
        self.options = panel.poll_options()
        self.window = self.field(
            "form.drop.label", format_duration(self.options.drop_window, panel.lang), "form.drop.hint", max_length=16,
        )

    def apply(self) -> None:
        self.options.drop_window = self.duration_of(self.window)


class DailyReminderModal(PanelModal):
    """Ajout ou modification d'un rappel quotidien des wars ou des SQ."""

    def __init__(self, panel: ConfigPanel, reminder: Reminder | None = None) -> None:
        super().__init__(panel, "form.edit_reminder.title" if reminder else "form.daily.title")
        self.reminder = reminder
        self.time = self.field(
            "form.time.label", reminder.time if reminder else "", "form.daily.time.hint", max_length=8,
        )
        self.text = self.field(
            "form.message.label", self.readable(reminder_text(self.settings, reminder)) if reminder else "",
            "form.daily.text.hint", style=PARAGRAPH, max_length=1900,
            placeholder=self.t("form.daily.text.placeholder"),
        )

    def apply(self) -> None:
        hhmm, text = self.time_of(self.time), self.text_of(self.text)
        reminders = self.panel.daily_reminders()
        kept = [r for r in reminders if r is not self.reminder]
        if len(kept) >= MAX_REMINDERS:
            raise FormError(self.t("error.too_many", max=MAX_REMINDERS))
        new = Reminder(hhmm, text)
        if self.reminder is not None and self.reminder.preset and text == reminder_text(self.settings, self.reminder):
            new = Reminder(hhmm, preset=self.reminder.preset)  # Texte par défaut inchangé
        reminders[:] = sorted([*kept, new], key=lambda r: r.time)
        if self.reminder is not None:
            self.panel.reminder = new


# --- Rappels libres et nettoyage ------------------------------------------------

class ReminderModal(PanelModal):
    """Ajout ou modification d'un rappel libre."""

    def __init__(self, panel: ConfigPanel, reminder: CustomReminder | None = None) -> None:
        super().__init__(panel, "form.edit_reminder.title" if reminder else "form.reminder.title")
        self.reminder = reminder
        day = hhmm = repeat = text = ""
        if reminder:
            when = datetime.datetime.fromtimestamp(reminder.next_at, zone(self.settings.timezone))
            day, hhmm = when.strftime(self.t("format.date_full")), f"{when:%H:%M}"
            repeat = repeat_text(reminder, panel.lang) if reminder.every else self.t("form.reminder.repeat.placeholder")
            text = self.readable(reminder.text)
        self.channel: discord.ui.ChannelSelect = discord.ui.ChannelSelect(
            channel_types=TEXT_CHANNELS, required=True,
            default_values=panel.existing([reminder.channel_id]) if reminder else [],
        )
        self.add_item(discord.ui.Label(text=self.t("form.channel.label"), component=self.channel))
        self.day = self.field(
            "form.reminder.day.label", day, "form.reminder.day.hint",
            required=False, max_length=20,
        )
        self.time = self.field("form.time.label", hhmm, "form.reminder.time.hint", max_length=8)
        self.repeat = self.field(
            "form.reminder.repeat.label", repeat, "form.reminder.repeat.hint",
            required=False, max_length=30, placeholder=self.t("form.reminder.repeat.placeholder"),
        )
        self.text = self.field(
            "form.message.label", text, style=PARAGRAPH, max_length=1900,
            placeholder=self.t("form.reminder.text.placeholder"),
        )

    def apply(self) -> None:
        settings = self.settings
        # Modifié alors qu'il vient d'être envoyé ou supprimé : il est recréé
        if len([r for r in settings.reminders if r is not self.reminder]) >= MAX_REMINDERS:
            raise FormError(self.t("error.too_many", max=MAX_REMINDERS))
        try:
            repeat = parse_repeat(self.repeat.value, self.panel.lang)
        except ValueError as e:
            raise FormError(self.t("error.repeat", value=self.repeat.value)) from e
        try:
            now = datetime.datetime.now(zone(settings.timezone))
            start = parse_start(self.day.value, self.time.value, now, self.panel.lang)
        except (ValueError, OverflowError) as e:
            raise FormError(self.t("error.start", value=f"{self.day.value} {self.time.value}".strip())) from e
        text = self.text_of(self.text)
        new = put_reminder(
            settings, self.channel.values[0].id, text, start, repeat, self.reminder.id if self.reminder else None
        )
        if self.reminder is not None:
            self.panel.reminder = new


class PurgeTimeModal(PanelModal):
    """Heure du nettoyage."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "form.purge.title")
        self.time = self.field(
            "form.time.label", self.settings.purge.time or "", "form.purge.hint", required=False, max_length=8,
        )

    def apply(self) -> None:
        self.settings.purge.time = self.time_of(self.time) if self.time.value.strip() else None
