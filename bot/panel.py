"""Panneau /toadette config : voir et modifier les réglages du serveur avec menus et formulaires.

Le panneau n'est visible que par la personne qui l'a ouvert. Chaque modification
est enregistrée tout de suite.
"""
import datetime
import re

import discord

from .reminders import (
    MAX_REMINDERS,
    change_timezone,
    parse_repeat,
    parse_start,
    put_reminder,
    repeat_text,
)
from .settings import (
    LANGUAGES,
    CustomReminder,
    GuildSettings,
    PollSettings,
    Reminder,
    get_settings,
    save_settings,
)
from .text import mentions_to_names, resolve_mentions, tr
from .timeutil import (
    format_duration,
    is_timezone,
    parse_duration,
    parse_time,
    parse_times,
    zone,
)

PANEL_COLOR = 0xF47FFF
SECTIONS = ("general", "sq", "war", "reminders", "purge")  # Menu ; la line-up est une page de War
# Salons textuels classiques et salons d'annonces (Discord les traite pareil pour écrire)
TEXT_CHANNELS = [discord.ChannelType.text, discord.ChannelType.news]
# Page -> section du menu
SECTION_OF = {
    "lineup": "war", "drops": "war", "sq_drops": "sq", "status": "general", "updates": "general",
}
_TIME_LINE = re.compile(r"^\s*\d{1,2}\s*([:hH]\s*(\d{2})?)?\s*$")


# --- Textes partagés avec les commandes ---------------------------------------

def section_name(section: str, lang: str) -> str:
    """Nom affiché d'une section."""
    return {
        "general": tr(lang, "Général", "General"),
        "sq": "SQ",
        "war": "War",
        "lineup": tr(lang, "War : line-up", "War: line-up"),
        "drops": tr(lang, "War : drops", "War: drops"),
        "sq_drops": tr(lang, "SQ : drops", "SQ: drops"),
        "reminders": tr(lang, "Rappels", "Reminders"),
        "status": tr(lang, "Général : allumage / arrêt", "General: start / stop"),
        "updates": tr(lang, "Général : mises à jour", "General: updates"),
        "purge": tr(lang, "Nettoyage", "Cleanup"),
    }[section]


def channel_text(channel_id: int | None, lang: str) -> str:
    """Mention du salon, ou « désactivé »."""
    return f"<#{channel_id}>" if channel_id else tr(lang, "❌ désactivé", "❌ off")


def reminders_text(reminders: list[Reminder], lang: str) -> str:
    """Aperçu des messages programmés (une ligne par message)."""
    if not reminders:
        return tr(lang, "aucun", "none")
    lines = []
    for r in sorted(reminders, key=lambda r: r.time):
        preview = r.text.replace("\n", " ⏎ ")
        lines.append(f"`{r.time}` {preview[:120]}{'…' if len(preview) > 120 else ''}")
    return "\n".join(lines)[:1024]


def parse_reminders(text: str, guild: discord.Guild) -> list[Reminder]:
    """Formulaire -> messages. Chaque message commence par une ligne avec l'heure seule.

        09:00
        Oubliez pas de voter
        @Membres
    """
    reminders: list[Reminder] = []
    for line in text.splitlines():
        if _TIME_LINE.match(line):
            reminders.append(Reminder(parse_time(line), ""))
        elif reminders:
            reminders[-1].text += line + "\n"
        elif line.strip():
            raise ValueError(line)
    for r in reminders:
        r.text = resolve_mentions(guild, r.text.strip())
    return sorted(reminders, key=lambda r: r.time)


def format_reminders(reminders: list[Reminder], guild: discord.Guild) -> str:
    """Messages -> texte du formulaire (mentions lisibles : @Rôle)."""
    return "\n\n".join(
        f"{r.time}\n{mentions_to_names(guild, r.text)}"
        for r in sorted(reminders, key=lambda r: r.time)
    )


def reminder_label(reminder: CustomReminder, settings: GuildSettings, lang: str) -> str:
    """Un rappel libre sur une ligne sans mention : « 25/12 20:30 (tous les mois) — texte »."""
    when = datetime.datetime.fromtimestamp(reminder.next_at, zone(settings.timezone))
    text = reminder.text.replace("\n", " ")
    return f"{when:%d/%m %H:%M} ({repeat_text(reminder, lang)}) — {text}"[:100]


def custom_reminders_text(reminders: list[CustomReminder], lang: str) -> str:
    """Rappels libres, du plus proche au plus lointain (limite de Discord : 4096 caractères)."""
    text = ""
    for index, r in enumerate(reminders):
        preview = r.text.replace("\n", " ⏎ ")
        line = (
            f"• <t:{r.next_at}:f> (<t:{r.next_at}:R>) <#{r.channel_id}> — *{repeat_text(r, lang)}*\n"
            f"  {preview[:120]}{'…' if len(preview) > 120 else ''}\n"
        )
        if len(text) + len(line) > 4000:
            return f"{text}… +{len(reminders) - index}"
        text += line
    return text or tr(lang, "Aucun rappel prévu.", "No reminder scheduled.")


def categories_text(options: PollSettings, lang: str) -> str:
    """Catégories activées, et quand un ❌ compte comme Dropped."""
    lines = [f"❕ Can sub : {on_off(options.sub, lang)}", f"✖️ Dropped : {on_off(options.dropped, lang)}"]
    if options.dropped:
        window = format_duration(options.drop_window)
        lines.append(tr(lang, f"Dropped si → ❌ à moins de **{window}**", f"Dropped if → ❌ less than **{window}** before"))
        lines.append(f"{tr(lang, 'Raisons', 'Reasons')} : {channel_text(options.drop_channel_id, lang)}")
    return "\n".join(lines)


def on_off(value: bool, lang: str) -> str:
    """✅ oui / ❌ non."""
    return tr(lang, "✅ oui", "✅ yes") if value else tr(lang, "❌ non", "❌ no")


def describe(settings: GuildSettings, section: str, lang: str) -> discord.Embed:
    """Résumé des réglages d'une section."""
    embed = discord.Embed(
        title=f"⚙️ Toadette — {section_name(section, lang)}",
        color=PANEL_COLOR,
    )
    sq, war, purge, lineup = settings.sq, settings.war, settings.purge, settings.lineup

    if section == "general":
        now = datetime.datetime.now(zone(settings.timezone))
        embed.description = tr(
            lang,
            "Choisis une section dans le menu pour la régler. "
            "Toutes les heures sont celles du fuseau ci-dessous.",
            "Pick a section in the menu to set it up. "
            "All times use the time zone below.",
        )
        embed.add_field(
            name=tr(lang, "Fuseau horaire", "Time zone"),
            value=f"`{settings.timezone}` ({tr(lang, 'il est', 'now')} {now:%H:%M})",
            inline=False,
        )
        status = settings.status
        embed.add_field(
            name=tr(lang, "Messages d'allumage / d'arrêt", "Start / stop messages"),
            value=(
                f"<#{status.channel_id}>\n"
                f"{tr(lang, 'Allumage', 'Start')} : {status.online_text.replace(chr(10), ' ⏎ ')[:200]}\n"
                f"{tr(lang, 'Arrêt', 'Stop')} : {status.offline_text.replace(chr(10), ' ⏎ ')[:200]}"
                if status.channel_id else tr(lang, "❌ désactivé", "❌ off")
            ),
            inline=False,
        )
        embed.add_field(
            name=tr(lang, "Annonces de mise à jour", "Update announcements"),
            value=(
                f"<#{settings.updates.channel_id}> ({LANGUAGES[settings.updates.language]})"
                if settings.updates.channel_id else tr(lang, "❌ désactivé", "❌ off")
            ),
            inline=False,
        )
        embed.add_field(name="SQ", value=channel_text(sq.channel_id, lang))
        embed.add_field(
            name=tr(lang, "Rappels", "Reminders"),
            value=str(len(settings.reminders)) if settings.reminders else tr(lang, "aucun", "none"),
        )
        embed.add_field(
            name="War",
            value=(
                f"{tr(lang, 'Sondages', 'Polls')} : {channel_text(war.channel_id, lang)}\n"
                f"Line-up : {channel_text(lineup.channel_id, lang)}"
            ),
        )
        embed.add_field(
            name=tr(lang, "Nettoyage", "Cleanup"),
            value=(
                f"{len(purge.channel_ids)} {tr(lang, 'salon(s) à', 'channel(s) at')} {purge.time}"
                if purge.channel_ids and purge.time
                else tr(lang, "❌ désactivé", "❌ off")
            ),
        )

    elif section == "status":
        status = settings.status
        embed.description = tr(
            lang,
            "Toadette écrit dans ce salon quand il s'allume et quand il s'éteint. Après un arrêt "
            "brutal (panne, coupure de courant), le message d'arrêt est envoyé au redémarrage.",
            "Toadette posts in this channel when it starts and when it stops. After a sudden stop "
            "(failure, power cut), the stop message is sent on restart.",
        )
        embed.add_field(name=tr(lang, "Salon", "Channel"), value=channel_text(status.channel_id, lang), inline=False)
        embed.add_field(
            name=tr(lang, "Allumage", "Start"), value=status.online_text.replace("\n", " ⏎ ")[:1024], inline=False
        )
        embed.add_field(
            name=tr(lang, "Arrêt", "Stop"), value=status.offline_text.replace("\n", " ⏎ ")[:1024], inline=False
        )

    elif section == "updates":
        updates = settings.updates
        embed.description = tr(
            lang,
            "Quand Toadette est mis à jour, il l'annonce dans ce salon avec la liste des nouveautés. "
            "Dès que tu choisis le salon, il y poste les nouveautés de la dernière version.",
            "When Toadette is updated, it announces it in this channel with the list of new features. "
            "As soon as you pick the channel, it posts the latest version's new features there.",
        )
        embed.add_field(name=tr(lang, "Salon", "Channel"), value=channel_text(updates.channel_id, lang))
        embed.add_field(name=tr(lang, "Langue", "Language"), value=LANGUAGES[updates.language])

    elif section == "sq":
        embed.description = tr(
            lang,
            "Toadette retient le planning posté dans le salon SQ. Chaque jour, elle vide le salon, puis "
            "poste les sondages des SQ des 24h suivantes et ouvre un lobby pour les ✅ avant chaque SQ.",
            "Toadette remembers the schedule posted in the SQ channel. Every day, she empties the channel, "
            "then posts the polls for the next 24 hours' SQs and opens a lobby for the ✅ before each SQ.",
        )
        embed.add_field(name=tr(lang, "Salon", "Channel"), value=channel_text(sq.channel_id, lang))
        embed.add_field(name=tr(lang, "Langue", "Language"), value=LANGUAGES[sq.language])
        embed.add_field(
            name=tr(lang, "Auteurs du planning", "Schedule authors"),
            value=", ".join(f"`{a}`" for a in sq.planning_authors) or tr(lang, "aucun", "none"),
            inline=False,
        )
        embed.add_field(
            name=tr(lang, "Horaires", "Times"),
            value=tr(
                lang,
                f"Salon vidé à **{sq.clean_time or 'jamais'}**\n"
                f"Sondages du jour à **{sq.polls_time}**\n"
                f"Lobby **{format_duration(sq.lobby_before)}** avant l'event, "
                f"supprimé **{format_duration(sq.cleanup_after)}** après le début",
                f"Channel emptied at **{sq.clean_time or 'never'}**\n"
                f"Day's polls at **{sq.polls_time}**\n"
                f"Lobby **{format_duration(sq.lobby_before)}** before the event, "
                f"deleted **{format_duration(sq.cleanup_after)}** after the start",
            ),
            inline=False,
        )
        embed.add_field(
            name=tr(lang, "Lien d'inscription", "Registration link"),
            value=sq.registration_url or tr(lang, "aucun", "none"),
            inline=False,
        )
        embed.add_field(
            name=tr(
                lang,
                "Rappels (seulement s'il reste une SQ dans la journée)",
                "Reminders (only if an SQ is left that day)",
            ),
            value=reminders_text(sq.pings, lang),
            inline=False,
        )
        embed.add_field(name=tr(lang, "Catégories", "Categories"), value=categories_text(sq, lang))
        embed.add_field(name=tr(lang, "Bouton Copier", "Copy button"), value=on_off(sq.copy_button, lang))

    elif section == "war":
        embed.description = tr(
            lang,
            "Chaque jour à l'heure des sondages, Toadette poste un sondage par horaire "
            "de war (pour les 24h suivantes).",
            "Every day at the poll time, Toadette posts one poll per war time "
            "(for the next 24 hours).",
        )
        embed.add_field(name=tr(lang, "Salon", "Channel"), value=channel_text(war.channel_id, lang))
        embed.add_field(name=tr(lang, "Langue", "Language"), value=LANGUAGES[war.language])
        embed.add_field(name=tr(lang, "Titre", "Title"), value=war.title)
        embed.add_field(
            name=tr(lang, "Horaires des wars", "War times"),
            value=", ".join(war.hours),
        )
        embed.add_field(name=tr(lang, "Sondages postés à", "Polls posted at"), value=war.polls_time)
        embed.add_field(name=tr(lang, "Catégories", "Categories"), value=categories_text(war, lang))
        embed.add_field(
            name=tr(lang, "Rappels", "Reminders"),
            value=reminders_text(war.reminders, lang),
            inline=False,
        )
        embed.add_field(
            name=tr(lang, "Bouton Copier", "Copy button"),
            value=on_off(war.copy_button, lang),
        )
        embed.add_field(
            name=tr(lang, "Joueurs manquants", "Missing players"),
            value=(
                tr(
                    lang,
                    f"À **{war.missing_time}**, pour les wars à qui il manque 1 à "
                    f"{war.max_missing} joueurs (✅) sur {war.team_size}.\n",
                    f"At **{war.missing_time}**, for wars missing 1 to "
                    f"{war.max_missing} players (✅) out of {war.team_size}.\n",
                )
                + f"Message : {war.missing_text.replace(chr(10), ' ⏎ ')[:300]}"
                if war.missing_time
                else tr(lang, "❌ désactivé", "❌ off")
            ),
            inline=False,
        )
        embed.add_field(
            name="📋 Line-up",
            value=(
                tr(
                    lang,
                    f"{channel_text(lineup.channel_id, lang)}, vérification du vocal "
                    f"{format_duration(lineup.check_before)} avant la war.\n",
                    f"{channel_text(lineup.channel_id, lang)}, voice check "
                    f"{format_duration(lineup.check_before)} before the war.\n",
                )
                if lineup.channel_id else tr(lang, "❌ désactivée\n", "❌ off\n")
            ) + tr(lang, "Bouton **📋 Line-up** pour la régler.", "**📋 Line-up** button to set it up."),
            inline=False,
        )

    elif section == "lineup":
        embed.description = tr(
            lang,
            "Le staff poste la line-up dans le salon : une ligne `LU` avec les joueurs "
            "mentionnés, une ligne `SUB` avec les remplaçants, et l'heure de la war "
            "(ex. 21h). Peu avant la war, pour chaque joueur LU absent des vocaux, "
            "Toadette pinge un SUB tiré au hasard.",
            "Staff post the line-up in the channel: an `LU` line with the players "
            "mentioned, a `SUB` line with the substitutes, and the war time (e.g. 21h). "
            "Shortly before the war, for each LU player missing from the voice channels, "
            "Toadette pings a random SUB.",
        )
        embed.add_field(name=tr(lang, "Salon", "Channel"), value=channel_text(lineup.channel_id, lang))
        embed.add_field(
            name=tr(lang, "Vocaux", "Voice channels"),
            value=" ".join(f"<#{c}>" for c in lineup.voice_ids) or tr(lang, "aucun", "none"),
        )
        embed.add_field(
            name=tr(lang, "Vérification", "Check"),
            value=tr(
                lang,
                f"**{format_duration(lineup.check_before)}** avant la war",
                f"**{format_duration(lineup.check_before)}** before the war",
            ),
        )
        embed.add_field(
            name=tr(lang, "Heure si la line-up n'en donne pas", "Time if the line-up has none"),
            value=lineup.default_time or tr(lang, "aucune (pas de vérification)", "none (no check)"),
            inline=False,
        )
        embed.add_field(
            name="Message",
            value=lineup.text.replace("\n", " ⏎ ")[:1024],
            inline=False,
        )

    elif section in ("drops", "sq_drops"):
        options = war if section == "drops" else sq
        window = format_duration(options.drop_window)
        embed.description = tr(
            lang,
            f"Un joueur ✅ ou ❕ qui clique ❌ moins de **{window}** avant "
            "passe en ✖️ Dropped. Si un salon est choisi ici, une popup lui demande d'abord "
            "pourquoi (raison obligatoire) : le drop n'est fait que s'il valide, et le staff reçoit "
            "dans ce salon qui drop, quand et pourquoi. Sans salon, le drop est "
            "fait directement, sans raison.",
            f"A ✅ or ❕ player who clicks ❌ less than **{window}** before "
            "becomes ✖️ Dropped. If a channel is chosen here, a popup first asks why (reason "
            "required): the drop only happens once confirmed, and the staff get who dropped, "
            "when and why in this channel. With no channel, the drop happens right away, with "
            "no reason.",
        )
        embed.add_field(name="✖️ Dropped", value=on_off(options.dropped, lang))
        embed.add_field(
            name=tr(lang, "Salon des drops", "Drops channel"), value=channel_text(options.drop_channel_id, lang)
        )
        embed.add_field(
            name=tr(lang, "Délai", "Window"),
            value=tr(lang, f"{window} (bouton Horaires de la page précédente)", f"{window} (Times button on the previous page)"),
        )

    elif section == "reminders":
        embed.description = custom_reminders_text(settings.reminders, lang)
        embed.set_footer(text=tr(
            lang,
            "Un message dans le salon de ton choix, au jour et à l'heure de ton choix, répété ou non.",
            "A message in the channel of your choice, on the day and time of your choice, repeated or not.",
        ))

    else:
        embed.description = tr(
            lang,
            "Chaque jour à l'heure choisie, Toadette vide ces salons "
            "(les messages épinglés sont gardés).",
            "Every day at the chosen time, Toadette empties these channels "
            "(pinned messages are kept).",
        )
        embed.add_field(
            name=tr(lang, "Salons", "Channels"),
            value=" ".join(f"<#{c}>" for c in purge.channel_ids) or tr(lang, "aucun", "none"),
            inline=False,
        )
        embed.add_field(
            name=tr(lang, "Heure", "Time"),
            value=purge.time or tr(lang, "❌ désactivé", "❌ off"),
        )
    return embed


# --- Panneau ------------------------------------------------------------------

class ConfigPanel(discord.ui.View):
    """Menu de section, puis les réglages de la section choisie."""

    def __init__(self, guild: discord.Guild, lang: str, section: str = "general") -> None:
        super().__init__(timeout=15 * 60)
        self.guild = guild
        self.lang = lang
        self.section = section
        self.reminder_id: int | None = None  # Rappel libre choisi dans le menu
        self.build()

    @property
    def settings(self) -> GuildSettings:
        """Réglages à jour du serveur."""
        return get_settings(self.guild.id)

    def t(self, french: str, english: str) -> str:
        """Texte dans la langue de la personne."""
        return tr(self.lang, french, english)

    def build(self) -> None:
        """(Re)crée les composants de la section affichée."""
        self.clear_items()
        self.add_item(SectionSelect(self))
        s = self.settings
        if self.section == "general":
            self.add_item(ModalButton(self, self.t("Fuseau horaire", "Time zone"), TimezoneModal, 1))
            self.add_item(PageButton(self, "status", self.t("💬 Allumage / arrêt", "💬 Start / stop"), 1))
            self.add_item(PageButton(self, "updates", self.t("🆕 Mises à jour", "🆕 Updates"), 1))
        elif self.section == "status":
            self.add_item(ChannelPicker(
                self, "status", s.status.channel_id,
                self.t("Salon des messages d'allumage / d'arrêt", "Start / stop messages channel"),
            ))
            self.add_item(ModalButton(self, self.t("Modifier les messages", "Edit the messages"), StatusModal, 2))
            self.add_item(DisableButton(self, "status", 2))
            self.add_item(PageButton(self, "general", self.t("⬅️ Retour", "⬅️ Back"), 2))
        elif self.section == "updates":
            self.add_item(ChannelPicker(
                self, "updates", s.updates.channel_id,
                self.t("Salon des annonces de mise à jour", "Update announcements channel"),
            ))
            self.add_item(LanguageSelect(self, "updates", s.updates.language))
            self.add_item(DisableButton(self, "updates", 3))
            self.add_item(PageButton(self, "general", self.t("⬅️ Retour", "⬅️ Back"), 3))
        elif self.section == "sq":
            self.add_item(ChannelPicker(self, "sq", s.sq.channel_id, self.t("Salon SQ", "SQ channel")))
            self.add_item(LanguageSelect(self, "sq", s.sq.language))
            self.add_item(ModalButton(self, self.t("Horaires", "Times"), SQTimingsModal, 3))
            self.add_item(ModalButton(self, self.t("Planning & inscription", "Schedule & registration"), SQPlanningModal, 3))
            self.add_item(ModalButton(self, self.t("Rappels", "Reminders"), SQPingsModal, 3))
            self.add_item(PageButton(self, "sq_drops", "✖️ Drops", 3))
            self.add_item(DisableButton(self, "sq", 4))
            self.add_poll_toggles("sq")
        elif self.section == "war":
            self.add_item(ChannelPicker(self, "war", s.war.channel_id, self.t("Salon des wars", "War channel")))
            self.add_item(LanguageSelect(self, "war", s.war.language))
            self.add_item(ModalButton(self, self.t("Horaires & titre", "Times & title"), WarTimesModal, 3))
            self.add_item(ModalButton(self, self.t("Rappels", "Reminders"), WarRemindersModal, 3))
            self.add_item(ModalButton(self, self.t("Joueurs manquants", "Missing players"), WarMissingModal, 3))
            self.add_item(PageButton(self, "lineup", "📋 Line-up", 3))
            self.add_item(PageButton(self, "drops", "✖️ Drops", 3))
            self.add_item(DisableButton(self, "war", 4))
            self.add_poll_toggles("war")
        elif self.section == "lineup":
            self.add_item(ChannelPicker(self, "lineup", s.lineup.channel_id, self.t("Salon de la line-up", "Line-up channel")))
            self.add_item(VoicePicker(self))
            self.add_item(ModalButton(self, self.t("Délai & message", "Timing & message"), LineupModal, 3))
            self.add_item(DisableButton(self, "lineup", 3))
            self.add_item(PageButton(self, "war", self.t("⚔️ Retour à War", "⚔️ Back to War"), 4))
        elif self.section in ("drops", "sq_drops"):
            section = SECTION_OF[self.section]
            self.add_item(ChannelPicker(
                self, section, getattr(s, section).drop_channel_id,
                self.t("Salon où le staff reçoit les drops", "Channel where staff get drops"),
                attribute="drop_channel_id",
            ))
            self.add_item(ClearDropChannelButton(self, section))
            self.add_item(PageButton(self, section, self.t("⬅️ Retour", "⬅️ Back"), 2))
        elif self.section == "reminders":
            if s.reminders:
                self.add_item(ReminderSelect(self))
            self.add_item(AddReminderButton(self))
            if self.selected_reminder() is not None:
                self.add_item(EditReminderButton(self))
                self.add_item(DeleteReminderButton(self))
        else:
            self.add_item(PurgePicker(self))
            self.add_item(ModalButton(self, self.t("Heure", "Time"), PurgeTimeModal, 2))
            self.add_item(DisableButton(self, "purge", 2))

    def add_poll_toggles(self, section: str) -> None:
        """Options des sondages : bouton Copier, Can sub et Dropped."""
        self.add_item(ToggleButton(self, section, "copy_button", ("Copier", "Copy")))
        self.add_item(ToggleButton(self, section, "sub", ("❕ Can sub", "❕ Can sub")))
        self.add_item(ToggleButton(self, section, "dropped", ("✖️ Dropped", "✖️ Dropped")))

    def selected_reminder(self) -> CustomReminder | None:
        """Rappel libre choisi dans le menu (None s'il n'existe plus)."""
        return next((r for r in self.settings.reminders if r.id == self.reminder_id), None)

    def embed(self) -> discord.Embed:
        """Résumé de la section affichée."""
        return describe(self.settings, self.section, self.lang)

    async def refresh(self, interaction: discord.Interaction) -> None:
        """Réaffiche le panneau à jour (après un choix ou un formulaire)."""
        self.build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def save(self, interaction: discord.Interaction, settings: GuildSettings) -> None:
        """Enregistre puis réaffiche."""
        save_settings(settings)
        await self.refresh(interaction)
        await after_change(settings, self.section)


async def after_change(settings: GuildSettings, section: str) -> None:
    """Effets immédiats d'un changement : sondages manquants, boutons, annonce de mise à jour."""
    if section in ("general", "updates"):
        # Salon des mises à jour choisi : il reçoit tout de suite la dernière version
        # pylint: disable-next=import-outside-toplevel
        from .updates import announce_to
        await announce_to(settings)
    if section == "war":
        # pylint: disable-next=import-outside-toplevel
        from .war import post_war_polls, refresh_copy_buttons
        await post_war_polls(settings)
        await refresh_copy_buttons(settings)
    if section == "sq":
        # pylint: disable-next=import-outside-toplevel
        from .sq import post_sq_polls
        await post_sq_polls(settings)


async def send_error(interaction: discord.Interaction, message: str) -> None:
    """Erreur visible seulement par la personne."""
    await interaction.response.send_message(f"⚠️ {message}", ephemeral=True)


# --- Composants ---------------------------------------------------------------

class SectionSelect(discord.ui.Select):
    """Choix de la section affichée."""

    def __init__(self, panel: ConfigPanel) -> None:
        self.panel = panel
        super().__init__(
            row=0,
            options=[
                discord.SelectOption(
                    label=section_name(s, panel.lang), value=s,
                    default=s == SECTION_OF.get(panel.section, panel.section),
                )
                for s in SECTIONS
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.panel.section = self.values[0]
        await self.panel.refresh(interaction)


class PageButton(discord.ui.Button):
    """Passe à une autre page de la même section (War <-> line-up)."""

    def __init__(self, panel: ConfigPanel, page: str, label: str, row: int) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=row)
        self.panel = panel
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        self.panel.section = self.page
        await self.panel.refresh(interaction)


class ChannelPicker(discord.ui.ChannelSelect):
    """Salon SQ ou salon des wars."""

    def __init__(
        self, panel: ConfigPanel, section: str, current: int | None, placeholder: str,
        row: int = 1, attribute: str = "channel_id",
    ) -> None:
        self.panel = panel
        self.section = section
        self.attribute = attribute
        super().__init__(
            row=row,
            placeholder=placeholder,
            channel_types=TEXT_CHANNELS,
            default_values=[discord.Object(id=current)] if current else [],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        setattr(getattr(settings, self.section), self.attribute, self.values[0].id)
        await self.panel.save(interaction, settings)


class ClearDropChannelButton(discord.ui.Button):
    """Plus de salon des drops : plus de raison demandée."""

    def __init__(self, panel: ConfigPanel, section: str) -> None:
        super().__init__(
            label=panel.t("Pas de salon (pas de raison)", "No channel (no reason)"),
            style=discord.ButtonStyle.danger, row=2,
        )
        self.panel = panel
        self.section = section

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        getattr(settings, self.section).drop_channel_id = None
        await self.panel.save(interaction, settings)


class ReminderSelect(discord.ui.Select):
    """Choix d'un rappel libre à modifier ou supprimer."""

    def __init__(self, panel: ConfigPanel) -> None:
        self.panel = panel
        super().__init__(
            row=1,
            placeholder=panel.t("Choisir un rappel à modifier ou supprimer", "Pick a reminder to edit or delete"),
            options=[
                discord.SelectOption(
                    label=reminder_label(r, panel.settings, panel.lang), value=str(r.id),
                    default=r.id == panel.reminder_id,
                )
                for r in panel.settings.reminders[:MAX_REMINDERS]
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.panel.reminder_id = int(self.values[0])
        await self.panel.refresh(interaction)


class AddReminderButton(discord.ui.Button):
    """Ouvre le formulaire d'un nouveau rappel."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(
            label=panel.t("➕ Ajouter", "➕ Add"), style=discord.ButtonStyle.success, row=2,
            disabled=len(panel.settings.reminders) >= MAX_REMINDERS,
        )
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(ReminderModal(self.panel, None))


class EditReminderButton(discord.ui.Button):
    """Ouvre le formulaire du rappel choisi."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(label=panel.t("Modifier", "Edit"), style=discord.ButtonStyle.primary, row=2)
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        reminder = self.panel.selected_reminder()
        if reminder is None:  # Envoyé ou supprimé entre-temps
            await self.panel.refresh(interaction)
            return
        await interaction.response.send_modal(ReminderModal(self.panel, reminder))


class DeleteReminderButton(discord.ui.Button):
    """Supprime le rappel choisi."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(label=panel.t("Supprimer", "Delete"), style=discord.ButtonStyle.danger, row=2)
        self.panel = panel

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        settings.reminders = [r for r in settings.reminders if r.id != self.panel.reminder_id]
        self.panel.reminder_id = None
        await self.panel.save(interaction, settings)


class PurgePicker(discord.ui.ChannelSelect):
    """Salons à vider chaque jour (plusieurs)."""

    def __init__(self, panel: ConfigPanel) -> None:
        self.panel = panel
        current = panel.settings.purge.channel_ids
        super().__init__(
            row=1,
            placeholder=panel.t("Salons à vider", "Channels to empty"),
            channel_types=TEXT_CHANNELS,
            min_values=0,
            max_values=25,
            default_values=[discord.Object(id=c) for c in current[:25]],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        settings.purge.channel_ids = [c.id for c in self.values]
        await self.panel.save(interaction, settings)


class VoicePicker(discord.ui.ChannelSelect):
    """Vocaux où les joueurs de la line-up doivent être."""

    def __init__(self, panel: ConfigPanel) -> None:
        self.panel = panel
        current = panel.settings.lineup.voice_ids
        super().__init__(
            row=2,
            placeholder=panel.t("Vocaux de la war", "War voice channels"),
            channel_types=[discord.ChannelType.voice, discord.ChannelType.stage_voice],
            min_values=0,
            max_values=25,
            default_values=[discord.Object(id=c) for c in current[:25]],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        settings.lineup.voice_ids = [c.id for c in self.values]
        await self.panel.save(interaction, settings)


class LanguageSelect(discord.ui.Select):
    """Langue des messages de la section."""

    def __init__(self, panel: ConfigPanel, section: str, current: str, row: int = 2) -> None:
        self.panel = panel
        self.section = section
        super().__init__(
            row=row,
            options=[
                discord.SelectOption(label=label, value=value, default=value == current)
                for value, label in LANGUAGES.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        getattr(settings, self.section).language = self.values[0]
        await self.panel.save(interaction, settings)


class ModalButton(discord.ui.Button):
    """Bouton qui ouvre un formulaire."""

    def __init__(self, panel: ConfigPanel, label: str, modal: type, row: int) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.primary, row=row)
        self.panel = panel
        self.modal = modal

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(self.modal(self.panel))


class DisableButton(discord.ui.Button):
    """Désactive la section (garde les autres réglages)."""

    def __init__(self, panel: ConfigPanel, section: str, row: int, label: str | None = None) -> None:
        super().__init__(
            label=label or panel.t("Désactiver", "Turn off"), style=discord.ButtonStyle.danger, row=row
        )
        self.panel = panel
        self.section = section

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        if self.section == "purge":
            settings.purge.channel_ids = []
        else:
            getattr(settings, self.section).channel_id = None
        await self.panel.save(interaction, settings)


class ToggleButton(discord.ui.Button):
    """Active / désactive une option (vert = activée)."""

    def __init__(self, panel: ConfigPanel, section: str, attribute: str, label: tuple[str, str]) -> None:
        value = getattr(getattr(panel.settings, section), attribute)
        super().__init__(
            label=f"{panel.t(*label)} : {panel.t('oui', 'on') if value else panel.t('non', 'off')}",
            style=discord.ButtonStyle.success if value else discord.ButtonStyle.secondary,
            row=4,
        )
        self.panel = panel
        self.section = section
        self.attribute = attribute

    async def callback(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        part = getattr(settings, self.section)
        setattr(part, self.attribute, not getattr(part, self.attribute))
        await self.panel.save(interaction, settings)


# --- Formulaires --------------------------------------------------------------

class PanelModal(discord.ui.Modal):
    """Formulaire lié au panneau."""

    def __init__(self, panel: ConfigPanel, title: str) -> None:
        super().__init__(title=title[:45])
        self.panel = panel

    def field(self, label: str, default: str, **kwargs) -> discord.ui.TextInput:
        """Ajoute un champ prérempli."""
        item = discord.ui.TextInput(label=label[:45], default=default, **kwargs)
        self.add_item(item)
        return item


class TimezoneModal(PanelModal):
    """Fuseau horaire du serveur."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("Fuseau horaire", "Time zone"))
        self.tz = self.field(
            panel.t("Fuseau (ex. Europe/Paris, America/New_York)", "Zone (e.g. America/New_York)"),
            panel.settings.timezone,
            max_length=64,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        name = self.tz.value.strip()
        if not is_timezone(name):
            await send_error(interaction, self.panel.t(
                f"Fuseau inconnu : `{name}`. Utilise /toadette general fuseau pour avoir la liste.",
                f"Unknown time zone: `{name}`. Use /toadette general fuseau to get the list.",
            ))
            return
        settings = self.panel.settings
        change_timezone(settings, name)
        await self.panel.save(interaction, settings)


class StatusModal(PanelModal):
    """Textes envoyés quand le bot s'allume et quand il s'éteint."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("Messages d'allumage / d'arrêt", "Start / stop messages"))
        status = panel.settings.status
        self.online = self.field(
            panel.t("Quand le bot s'allume", "When the bot starts"),
            mentions_to_names(panel.guild, status.online_text),
            style=discord.TextStyle.paragraph, max_length=1500,
        )
        self.offline = self.field(
            panel.t("Quand le bot s'éteint", "When the bot stops"),
            mentions_to_names(panel.guild, status.offline_text),
            style=discord.TextStyle.paragraph, max_length=1500,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        status = settings.status
        status.online_text = resolve_mentions(self.panel.guild, self.online.value.strip()) or status.online_text
        status.offline_text = resolve_mentions(self.panel.guild, self.offline.value.strip()) or status.offline_text
        await self.panel.save(interaction, settings)


class SQTimingsModal(PanelModal):
    """Horaires des SQ : vidage du salon, sondages, lobby, Dropped."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("SQ : horaires", "SQ: times"))
        sq = panel.settings.sq
        self.clean = self.field(
            panel.t("Salon vidé à (ex. 23:30, vide = jamais)", "Channel emptied at (empty = never)"),
            sq.clean_time or "", required=False, max_length=8,
        )
        self.polls = self.field(
            panel.t("Sondages du jour postés à (ex. 23:35)", "Day's polls posted at (e.g. 23:35)"),
            sq.polls_time, max_length=8,
        )
        self.lobby = self.field(
            panel.t("Lobby avant l'event (ex. 1h)", "Lobby before the event (e.g. 1h)"),
            format_duration(sq.lobby_before), max_length=16,
        )
        self.cleanup = self.field(
            panel.t("Lobby supprimé après le début (ex. 4h)", "Lobby deleted after the start (e.g. 4h)"),
            format_duration(sq.cleanup_after), max_length=16,
        )
        self.drop = self.field(
            panel.t("Dropped si ❌ à moins de (ex. 2h)", "Dropped if ❌ less than (e.g. 2h)"),
            format_duration(sq.drop_window), max_length=16,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            clean = parse_time(self.clean.value) if self.clean.value.strip() else None
            polls = parse_time(self.polls.value)
            lobby, cleanup, drop = (
                parse_duration(f.value) for f in (self.lobby, self.cleanup, self.drop)
            )
        except ValueError:
            await send_error(interaction, self.panel.t(
                "Heure ou durée invalide. Exemples : 20h30, 23:35 ; 1h30, 90m.",
                "Invalid time or duration. Examples: 20h30, 23:35; 1h30, 90m.",
            ))
            return
        settings = self.panel.settings
        sq = settings.sq
        sq.clean_time, sq.polls_time = clean, polls
        sq.lobby_before, sq.cleanup_after, sq.drop_window = lobby, cleanup, drop
        await self.panel.save(interaction, settings)


class SQPlanningModal(PanelModal):
    """Qui peut poster le planning, et lien d'inscription des squads."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("SQ : planning et inscription", "SQ: schedule & registration"))
        sq = panel.settings.sq
        self.authors = self.field(
            panel.t("Auteurs du planning (un par ligne)", "Schedule authors (one per line)"),
            "\n".join(sq.planning_authors),
            style=discord.TextStyle.paragraph, required=False, max_length=1000,
        )
        self.url = self.field(
            panel.t("Lien du salon d'inscription (facultatif)", "Registration channel link (optional)"),
            sq.registration_url, required=False, max_length=200,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        settings.sq.planning_authors = [a.strip() for a in self.authors.value.splitlines() if a.strip()]
        settings.sq.registration_url = self.url.value.strip()
        await self.panel.save(interaction, settings)


REMINDERS_HELP_FR = "Heure sur une ligne, message en dessous"
REMINDERS_HELP_EN = "Time on its own line, message below"


class RemindersModal(PanelModal):
    """Rappels quotidiens des SQ ou des wars."""

    section = ""
    attribute = ""

    def __init__(self, panel: ConfigPanel, title: str) -> None:
        super().__init__(panel, title)
        reminders = getattr(getattr(panel.settings, self.section), self.attribute)
        self.text = self.field(
            panel.t(REMINDERS_HELP_FR, REMINDERS_HELP_EN),
            format_reminders(reminders, panel.guild),
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=4000,
            placeholder="09:00\nOubliez pas de voter\n@Membres\n\n13:00\n...",
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            reminders = parse_reminders(self.text.value, self.panel.guild)
        except ValueError as e:
            await send_error(interaction, self.panel.t(
                f"Chaque message doit commencer par une ligne avec l'heure seule (ex. 09:00). "
                f"Ligne incorrecte : `{e}`",
                f"Each message must start with a line holding only the time (e.g. 09:00). "
                f"Wrong line: `{e}`",
            ))
            return
        settings = self.panel.settings
        setattr(getattr(settings, self.section), self.attribute, reminders)
        await self.panel.save(interaction, settings)


class SQPingsModal(RemindersModal):
    """Rappels du salon SQ."""

    section, attribute = "sq", "pings"

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("SQ : rappels", "SQ: reminders"))


class WarRemindersModal(RemindersModal):
    """Rappels du salon des wars."""

    section, attribute = "war", "reminders"

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("War : rappels", "War: reminders"))


class WarTimesModal(PanelModal):
    """Horaires des wars, heure des sondages, titre, délai Dropped."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("War : horaires et titre", "War: times & title"))
        war = panel.settings.war
        self.hours = self.field(
            panel.t("Horaires des wars (ex. 20 21 22 23)", "War times (e.g. 20 21 22 23)"),
            " ".join(war.hours), max_length=200,
        )
        self.polls_time = self.field(
            panel.t("Heure des sondages (ex. 23:35)", "Poll time (e.g. 23:35)"),
            war.polls_time, max_length=8,
        )
        self.poll_title = self.field(
            panel.t("Titre des sondages", "Poll title"), war.title, max_length=50
        )
        self.drop = self.field(
            panel.t("Dropped si ❌ à moins de (ex. 2h)", "Dropped if ❌ less than (e.g. 2h)"),
            format_duration(war.drop_window), max_length=16,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            hours = parse_times(self.hours.value)
            polls_time = parse_time(self.polls_time.value)
            drop = parse_duration(self.drop.value)
        except ValueError:
            await send_error(interaction, self.panel.t(
                "Heure ou durée invalide. Exemples : 20, 20h30, 23:35 ; 2h, 90m.",
                "Invalid time or duration. Examples: 20, 20h30, 23:35; 2h, 90m.",
            ))
            return
        settings = self.panel.settings
        war = settings.war
        war.hours, war.polls_time, war.drop_window = hours, polls_time, drop
        war.title = self.poll_title.value.strip() or "War"
        await self.panel.save(interaction, settings)


class WarMissingModal(PanelModal):
    """Message des joueurs manquants."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("War : joueurs manquants", "War: missing players"))
        war = panel.settings.war
        self.time = self.field(
            panel.t("Heure (vide = désactivé)", "Time (empty = off)"),
            war.missing_time or "", required=False, max_length=8,
        )
        self.team = self.field(panel.t("Joueurs par équipe", "Players per team"), str(war.team_size), max_length=2)
        self.max = self.field(
            panel.t("Manquants max pour être signalé", "Max missing to be reported"),
            str(war.max_missing), max_length=2,
        )
        self.text = self.field(
            panel.t("Message ({manquants} = la liste)", "Message ({manquants} = the list)"),
            mentions_to_names(panel.guild, war.missing_text),
            style=discord.TextStyle.paragraph, max_length=1500,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            time_value = parse_time(self.time.value) if self.time.value.strip() else None
            team, max_missing = int(self.team.value), int(self.max.value)
            if team < 1 or max_missing < 1:
                raise ValueError
        except ValueError:
            await send_error(interaction, self.panel.t(
                "Heure ou nombre invalide.", "Invalid time or number.",
            ))
            return
        settings = self.panel.settings
        war = settings.war
        war.missing_time, war.team_size, war.max_missing = time_value, team, max_missing
        war.missing_text = resolve_mentions(self.panel.guild, self.text.value.strip()) or "{manquants}"
        await self.panel.save(interaction, settings)


class LineupModal(PanelModal):
    """Délai de vérification, heure par défaut et message de la line-up."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("Line-up : délai et message", "Line-up: timing & message"))
        lineup = panel.settings.lineup
        self.before = self.field(
            panel.t("Vérification avant la war (ex. 9m)", "Check before the war (e.g. 9m)"),
            format_duration(lineup.check_before), max_length=16,
        )
        self.default = self.field(
            panel.t("Heure si la line-up n'en donne pas", "Time if the line-up has none"),
            lineup.default_time or "", required=False, max_length=8,
        )
        self.text = self.field(
            panel.t("Message ({sub} = le sub, {heure} = l'heure)", "Message ({sub}, {heure} = time)"),
            lineup.text, style=discord.TextStyle.paragraph, max_length=1500,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            before = parse_duration(self.before.value)
            default = parse_time(self.default.value) if self.default.value.strip() else None
            if before < 1:
                raise ValueError
        except ValueError:
            await send_error(interaction, self.panel.t(
                "Durée ou heure invalide. Exemples : 9m, 10 ; 21h, 21:00.",
                "Invalid duration or time. Examples: 9m, 10; 21h, 21:00.",
            ))
            return
        settings = self.panel.settings
        lineup = settings.lineup
        lineup.check_before, lineup.default_time = before, default
        lineup.text = self.text.value.strip() or lineup.text
        await self.panel.save(interaction, settings)


class PurgeTimeModal(PanelModal):
    """Heure du nettoyage."""

    def __init__(self, panel: ConfigPanel) -> None:
        super().__init__(panel, panel.t("Nettoyage : heure", "Cleanup: time"))
        self.time = self.field(
            panel.t("Heure (ex. 23:30, vide = désactivé)", "Time (e.g. 23:30, empty = off)"),
            panel.settings.purge.time or "", required=False, max_length=8,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            value = parse_time(self.time.value) if self.time.value.strip() else None
        except ValueError:
            await send_error(interaction, self.panel.t("Heure invalide.", "Invalid time."))
            return
        settings = self.panel.settings
        settings.purge.time = value
        await self.panel.save(interaction, settings)


class ReminderModal(PanelModal):
    """Ajout ou modification d'un rappel libre."""

    def __init__(self, panel: ConfigPanel, reminder: CustomReminder | None) -> None:
        super().__init__(
            panel,
            panel.t("Nouveau rappel", "New reminder") if reminder is None
            else panel.t("Modifier le rappel", "Edit the reminder"),
        )
        self.reminder_id = reminder.id if reminder else None
        day = hhmm = repeat = text = ""
        if reminder:
            when = datetime.datetime.fromtimestamp(reminder.next_at, zone(panel.settings.timezone))
            day, hhmm = f"{when:%d/%m/%Y}", f"{when:%H:%M}"
            repeat = repeat_text(reminder, panel.lang) if reminder.every else panel.t("non", "no")
            text = mentions_to_names(panel.guild, reminder.text)
        self.channel: discord.ui.ChannelSelect = discord.ui.ChannelSelect(
            channel_types=TEXT_CHANNELS, required=True,
            default_values=[discord.Object(id=reminder.channel_id)] if reminder else [],
        )
        self.add_item(discord.ui.Label(text=panel.t("Salon", "Channel"), component=self.channel))
        self.day = self.described(
            panel.t("Jour", "Day"),
            panel.t(
                "25/12, 25/12/2027, demain, lundi… Vide : la prochaine fois qu'il est cette heure.",
                "25/12 (day/month), 25/12/2027, tomorrow, monday… Empty: next time it is that hour.",
            ),
            default=day, required=False, max_length=20,
        )
        self.time = self.described(panel.t("Heure", "Time"), "20h30, 9:00…", default=hhmm, max_length=8)
        self.repeat = self.described(
            panel.t("Répétition", "Repeat"),
            panel.t("non, 1 jour, 3 jours, 2 semaines, 1 mois, 6h…", "no, 1 day, 3 days, 2 weeks, 1 month, 6h…"),
            default=repeat, required=False, max_length=30, placeholder=panel.t("non", "no"),
        )
        self.text = self.described(
            "Message", None, default=text, style=discord.TextStyle.paragraph, max_length=1500,
            placeholder=panel.t("@Membres réunion ce soir !", "@Members meeting tonight!"),
        )

    def described(self, label: str, description: str | None, **kwargs) -> discord.ui.TextInput:
        """Ajoute un champ texte avec une explication sous son nom."""
        item: discord.ui.TextInput = discord.ui.TextInput(**kwargs)
        self.add_item(discord.ui.Label(text=label, description=description, component=item))
        return item

    async def on_submit(self, interaction: discord.Interaction) -> None:
        settings = self.panel.settings
        if self.reminder_id is None and len(settings.reminders) >= MAX_REMINDERS:
            await send_error(interaction, self.panel.t(
                f"{MAX_REMINDERS} rappels au maximum.", f"{MAX_REMINDERS} reminders at most.",
            ))
            return
        try:
            repeat = parse_repeat(self.repeat.value)
        except ValueError:
            await send_error(interaction, self.panel.t(
                f"Répétition invalide : `{self.repeat.value}`. Exemples : non, 1 jour, 2 semaines, 1 mois, 6h.",
                f"Invalid repeat: `{self.repeat.value}`. Examples: no, 1 day, 2 weeks, 1 month, 6h.",
            ))
            return
        try:
            start = parse_start(
                self.day.value, self.time.value, datetime.datetime.now(zone(settings.timezone))
            )
        except (ValueError, OverflowError):
            await send_error(interaction, self.panel.t(
                "Jour ou heure invalide, ou déjà passé. Exemples : 25/12, demain, lundi ; 20h30.",
                "Invalid or past day or time. Examples: 25/12 (day/month), tomorrow, monday; 20:30.",
            ))
            return
        text = resolve_mentions(self.panel.guild, self.text.value.strip())
        if not text:
            await send_error(interaction, self.panel.t("Le message est vide.", "The message is empty."))
            return
        reminder = put_reminder(
            settings, self.channel.values[0].id, text, start, repeat, self.reminder_id
        )
        self.panel.reminder_id = reminder.id
        await self.panel.save(interaction, settings)
