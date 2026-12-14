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
from .settings import CustomReminder, Reminder
from .text import mentions_to_names, resolve_mentions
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

    def __init__(self, panel: ConfigPanel, french: str, english: str) -> None:
        super().__init__(title=panel.t(french, english)[:45])
        self.panel = panel
        self.t = panel.t
        self.settings = panel.settings

    def field(self, label: str, default: str, hint: str | None = None, **kwargs) -> discord.ui.TextInput:
        """Ajoute un champ prérempli, avec une explication sous son nom."""
        # Discord refuse un texte prérempli plus long que la limite du champ
        item: discord.ui.TextInput = discord.ui.TextInput(default=default[:kwargs.get("max_length", 4000)], **kwargs)
        self.add_item(discord.ui.Label(text=label[:45], description=hint and hint[:100], component=item))
        return item

    def time_of(self, item: discord.ui.TextInput) -> str:
        """Heure saisie, "HH:MM"."""
        try:
            return parse_time(item.value)
        except ValueError as e:
            raise FormError(self.t(
                f"Heure invalide : `{item.value}`. Exemples : 20, 20h30, 23:35.",
                f"Invalid time: `{item.value}`. Examples: 20, 20h30, 23:35.",
            )) from e

    def duration_of(self, item: discord.ui.TextInput) -> int:
        """Durée saisie, en minutes."""
        try:
            return parse_duration(item.value)
        except ValueError as e:
            raise FormError(self.t(
                f"Durée invalide : `{item.value}`. Exemples : 2h, 1h30, 90m.",
                f"Invalid duration: `{item.value}`. Examples: 2h, 1h30, 90m.",
            )) from e

    def text_of(self, item: discord.ui.TextInput) -> str:
        """Message saisi, avec les "@Rôle" transformés en vraies mentions."""
        text = resolve_mentions(self.panel.guild, item.value.strip())
        if not text:
            raise FormError(self.t("Le message est vide.", "The message is empty."))
        return text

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
        super().__init__(panel, "Fuseau horaire", "Time zone")
        self.tz = self.field(
            self.t("Fuseau", "Zone"), self.settings.timezone,
            self.t("ex. Europe/Paris, America/New_York", "e.g. Europe/Paris, America/New_York"), max_length=64,
        )

    def apply(self) -> None:
        name = self.tz.value.strip()
        if not is_timezone(name):
            raise FormError(self.t(
                f"Fuseau inconnu : `{name}`. `/toadette general fuseau` propose la liste.",
                f"Unknown time zone: `{name}`. `/toadette general fuseau` suggests the list.",
            ))
        change_timezone(self.settings, name)


class StatusModal(PanelModal):
    """Textes envoyés quand le bot s'allume et quand il s'éteint."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "Allumage et arrêt", "Start and stop")
        status = self.settings.status
        self.online = self.field(
            self.t("Quand le bot s'allume", "When the bot starts"), self.readable(status.online_text),
            style=PARAGRAPH, max_length=1500,
        )
        self.offline = self.field(
            self.t("Quand le bot s'éteint", "When the bot stops"), self.readable(status.offline_text),
            style=PARAGRAPH, max_length=1500,
        )

    def apply(self) -> None:
        online, offline = self.text_of(self.online), self.text_of(self.offline)
        self.settings.status.online_text, self.settings.status.offline_text = online, offline


# --- SQ -----------------------------------------------------------------------

class SQPlanningModal(PanelModal):
    """Qui peut poster le planning."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "Auteurs du planning", "Schedule authors")
        self.authors = self.field(
            self.t("Auteurs, un par ligne", "Authors, one per line"),
            "\n".join(self.settings.sq.planning_authors),
            self.t("Noms d'utilisateur (pas les pseudos) ou nom du salon d'annonces suivi",
                   "Usernames (not display names) or name of the followed announcement channel"),
            style=PARAGRAPH, required=False, max_length=1000,
        )

    def apply(self) -> None:
        self.settings.sq.planning_authors = [a.strip() for a in self.authors.value.splitlines() if a.strip()]


class SQPollsModal(PanelModal):
    """Heures du vidage du salon et des sondages SQ."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "SQ : horaires", "SQ: times")
        sq = self.settings.sq
        self.clean = self.field(
            self.t("Salon vidé à", "Channel emptied at"), sq.clean_time or "",
            self.t("ex. 23:30. Vide : jamais", "e.g. 23:30. Empty: never"), required=False, max_length=8,
        )
        self.polls = self.field(
            self.t("Sondages postés à", "Polls posted at"), sq.polls_time,
            self.t("ex. 23:35, juste après le vidage", "e.g. 23:35, right after the cleanup"), max_length=8,
        )

    def apply(self) -> None:
        clean = self.time_of(self.clean) if self.clean.value.strip() else None
        polls = self.time_of(self.polls)
        self.settings.sq.clean_time, self.settings.sq.polls_time = clean, polls


class SQLobbyModal(PanelModal):
    """Ouverture et suppression du lobby, lien d'inscription."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "SQ : lobby", "SQ: lobby")
        sq = self.settings.sq
        self.before = self.field(
            self.t("Ouvert avant la SQ", "Opened before the SQ"), format_duration(sq.lobby_before),
            self.t("ex. 1h. 0 : pas de lobby", "e.g. 1h. 0: no lobby"), max_length=16,
        )
        self.after = self.field(
            self.t("Supprimé après le début", "Deleted after the start"), format_duration(sq.cleanup_after),
            self.t("ex. 4h", "e.g. 4h"), max_length=16,
        )
        self.url = self.field(
            self.t("Lien du salon d'inscription", "Registration channel link"), sq.registration_url,
            self.t("Facultatif. Le lobby explique alors comment inscrire les squads",
                   "Optional. The lobby then explains how to register squads"),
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
        super().__init__(panel, "War : horaires et titre", "War: times and title")
        war = self.settings.war
        self.hours = self.field(
            self.t("Horaires des wars", "War times"), " ".join(war.hours),
            self.t("ex. 20 21 22 23 ou 20h30 21h30", "e.g. 20 21 22 23 or 20h30 21h30"), max_length=200,
        )
        self.polls = self.field(
            self.t("Sondages postés à", "Polls posted at"), war.polls_time,
            self.t("ex. 23:35, pour les wars des 24h suivantes", "e.g. 23:35, for the next 24 hours' wars"),
            max_length=8,
        )
        self.poll_title = self.field(
            self.t("Titre des sondages", "Poll title"), war.title,
            self.t("Suivi de l'heure : « War 21 »", "Followed by the time: \"War 21\""), max_length=50,
        )

    def apply(self) -> None:
        try:
            hours = parse_times(self.hours.value)
        except ValueError as e:
            raise FormError(self.t(
                f"Horaires invalides : `{self.hours.value}`. Exemples : 20 21 22 23 ou 20h30 21h30.",
                f"Invalid times: `{self.hours.value}`. Examples: 20 21 22 23 or 20h30 21h30.",
            )) from e
        polls = self.time_of(self.polls)
        war = self.settings.war
        war.hours, war.polls_time, war.title = hours, polls, self.poll_title.value.strip() or "War"


class WarMissingModal(PanelModal):
    """Message des joueurs manquants."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "Joueurs manquants", "Missing players")
        war = self.settings.war
        self.time = self.field(
            self.t("Heure", "Time"), war.missing_time or "",
            self.t("ex. 17h. Vide : désactivé", "e.g. 17h. Empty: off"), required=False, max_length=8,
        )
        self.team = self.field(self.t("Joueurs par équipe", "Players per team"), str(war.team_size), max_length=2)
        self.max = self.field(
            self.t("Manquants au maximum", "Missing at most"), str(war.max_missing),
            self.t("Une war à qui il manque plus de joueurs n'est pas signalée",
                   "A war missing more players isn't reported"), max_length=2,
        )
        self.text = self.field(
            "Message", self.readable(war.missing_text),
            self.t("{manquants} = la liste. @Rôle pinge", "{manquants} = the list. @Role pings"),
            style=PARAGRAPH, max_length=1500,
        )

    def apply(self) -> None:
        time_value = self.time_of(self.time) if self.time.value.strip() else None
        try:
            team, most = int(self.team.value), int(self.max.value)
        except ValueError:
            team = most = 0
        if team < 1 or most < 1:
            raise FormError(self.t("Il faut des nombres d'au moins 1.", "Numbers must be at least 1."))
        text = self.text_of(self.text)
        war = self.settings.war
        war.missing_time, war.team_size, war.max_missing, war.missing_text = time_value, team, most, text


class LineupModal(PanelModal):
    """Délai de vérification, heure par défaut et message de la line-up."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "Line-up", "Line-up")
        lineup = self.settings.lineup
        self.before = self.field(
            self.t("Vérification avant la war", "Check before the war"), format_duration(lineup.check_before),
            self.t("ex. 9m", "e.g. 9m"), max_length=16,
        )
        self.default = self.field(
            self.t("Heure par défaut", "Default time"), lineup.default_time or "",
            self.t("Si la line-up n'en donne pas. Vide : line-up ignorée", "If the line-up has none. Empty: ignored"),
            required=False, max_length=8,
        )
        self.text = self.field(
            "Message", self.readable(lineup.text),
            self.t("{sub} = le remplaçant pingé, {heure} = l'heure de la war",
                   "{sub} = the pinged substitute, {heure} = the war time"),
            style=PARAGRAPH, max_length=1500,
        )

    def apply(self) -> None:
        before = self.duration_of(self.before)
        if before < 1:
            raise FormError(self.t("Le délai doit être d'au moins 1 minute.", "The delay must be at least 1 minute."))
        default = self.time_of(self.default) if self.default.value.strip() else None
        text = self.text_of(self.text)
        lineup = self.settings.lineup
        lineup.check_before, lineup.default_time, lineup.text = before, default, text


# --- Communs aux wars et aux SQ -----------------------------------------------

class DropWindowModal(PanelModal):
    """Délai du Dropped de la section ouverte."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "Délai du Dropped", "Dropped window")
        self.options = panel.poll_options()
        self.window = self.field(
            self.t("Dropped si ❌ à moins de", "Dropped if ❌ less than"), format_duration(self.options.drop_window),
            self.t("avant le début, ex. 2h", "before the start, e.g. 2h"), max_length=16,
        )

    def apply(self) -> None:
        self.options.drop_window = self.duration_of(self.window)


class DailyReminderModal(PanelModal):
    """Ajout ou modification d'un rappel quotidien des wars ou des SQ."""

    def __init__(self, panel: ConfigPanel, reminder: Reminder | None = None) -> None:
        if reminder is None:
            super().__init__(panel, "Nouveau rappel quotidien", "New daily reminder")
        else:
            super().__init__(panel, "Modifier le rappel", "Edit the reminder")
        self.reminder = reminder
        self.time = self.field(
            self.t("Heure", "Time"), reminder.time if reminder else "",
            self.t("Chaque jour à cette heure, ex. 9h, 13:00", "Every day at this time, e.g. 9h, 13:00"), max_length=8,
        )
        self.text = self.field(
            "Message", self.readable(reminder.text) if reminder else "",
            self.t("@Rôle pinge ce rôle", "@Role pings that role"), style=PARAGRAPH, max_length=1900,
            placeholder=self.t("Oubliez pas de voter @Membres", "Don't forget to vote @Members"),
        )

    def apply(self) -> None:
        hhmm, text = self.time_of(self.time), self.text_of(self.text)
        reminders = self.panel.daily_reminders()
        kept = [r for r in reminders if r is not self.reminder]
        if len(kept) >= MAX_REMINDERS:
            raise FormError(self.t(f"{MAX_REMINDERS} rappels au maximum.", f"{MAX_REMINDERS} reminders at most."))
        new = Reminder(hhmm, text)
        reminders[:] = sorted([*kept, new], key=lambda r: r.time)
        if self.reminder is not None:
            self.panel.reminder = new


# --- Rappels libres et nettoyage ------------------------------------------------

class ReminderModal(PanelModal):
    """Ajout ou modification d'un rappel libre."""

    def __init__(self, panel: ConfigPanel, reminder: CustomReminder | None = None) -> None:
        if reminder is None:
            super().__init__(panel, "Nouveau rappel", "New reminder")
        else:
            super().__init__(panel, "Modifier le rappel", "Edit the reminder")
        self.reminder = reminder
        day = hhmm = repeat = text = ""
        if reminder:
            when = datetime.datetime.fromtimestamp(reminder.next_at, zone(self.settings.timezone))
            day, hhmm = f"{when:%d/%m/%Y}", f"{when:%H:%M}"
            repeat = repeat_text(reminder, panel.lang) if reminder.every else self.t("non", "no")
            text = self.readable(reminder.text)
        self.channel: discord.ui.ChannelSelect = discord.ui.ChannelSelect(
            channel_types=TEXT_CHANNELS, required=True,
            default_values=panel.existing([reminder.channel_id]) if reminder else [],
        )
        self.add_item(discord.ui.Label(text=self.t("Salon", "Channel"), component=self.channel))
        self.day = self.field(
            self.t("Jour", "Day"), day,
            self.t("25/12, 25/12/2027, demain, lundi… Vide : la prochaine fois qu'il est cette heure.",
                   "25/12 (day/month), 25/12/2027, tomorrow, monday… Empty: next time it is that hour."),
            required=False, max_length=20,
        )
        self.time = self.field(self.t("Heure", "Time"), hhmm, "20h30, 9:00…", max_length=8)
        self.repeat = self.field(
            self.t("Répétition", "Repeat"), repeat,
            self.t("non, 1 jour, 3 jours, 2 semaines, 1 mois, 6h…", "no, 1 day, 3 days, 2 weeks, 1 month, 6h…"),
            required=False, max_length=30, placeholder=self.t("non", "no"),
        )
        self.text = self.field(
            "Message", text, style=PARAGRAPH, max_length=1900,
            placeholder=self.t("@Membres réunion ce soir !", "@Members meeting tonight!"),
        )

    def apply(self) -> None:
        settings = self.settings
        # Modifié alors qu'il vient d'être envoyé ou supprimé : il est recréé
        if len([r for r in settings.reminders if r is not self.reminder]) >= MAX_REMINDERS:
            raise FormError(self.t(f"{MAX_REMINDERS} rappels au maximum.", f"{MAX_REMINDERS} reminders at most."))
        try:
            repeat = parse_repeat(self.repeat.value)
        except ValueError as e:
            raise FormError(self.t(
                f"Répétition invalide : `{self.repeat.value}`. Exemples : non, 1 jour, 2 semaines, 1 mois, 6h.",
                f"Invalid repeat: `{self.repeat.value}`. Examples: no, 1 day, 2 weeks, 1 month, 6h.",
            )) from e
        try:
            start = parse_start(self.day.value, self.time.value, datetime.datetime.now(zone(settings.timezone)))
        except (ValueError, OverflowError) as e:
            raise FormError(self.t(
                "Jour ou heure invalide, ou déjà passé. Exemples : 25/12, demain, lundi ; 20h30.",
                "Invalid or past day or time. Examples: 25/12 (day/month), tomorrow, monday; 20:30.",
            )) from e
        text = self.text_of(self.text)
        new = put_reminder(
            settings, self.channel.values[0].id, text, start, repeat, self.reminder.id if self.reminder else None
        )
        if self.reminder is not None:
            self.panel.reminder = new


class PurgeTimeModal(PanelModal):
    """Heure du nettoyage."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, "Heure du nettoyage", "Cleanup time")
        self.time = self.field(
            self.t("Heure", "Time"), self.settings.purge.time or "",
            self.t("ex. 23:30. Vide : désactivé", "e.g. 23:30. Empty: off"), required=False, max_length=8,
        )

    def apply(self) -> None:
        self.settings.purge.time = self.time_of(self.time) if self.time.value.strip() else None
