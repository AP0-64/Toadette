"""Commandes slash, toutes sous /toadette (aucun conflit avec les commandes d'autres bots).

/toadette help est ouvert à tous. /toadette config et les réglages sont réservés
aux membres qui ont « Gérer le serveur » : vérifié par le bot, car Discord ne
règle les permissions par défaut que pour /toadette en entier.

Noms et descriptions viennent de bot/locales (clés cmd.* et opt.*) : anglais par défaut,
et traduits par Discord dans la langue de chacun.
"""
import datetime
import inspect
import zoneinfo
from collections.abc import Callable
from typing import Any

import discord
from discord import app_commands

from .client import tree
from .help import TOPICS, HelpView, help_page
from .i18n import L, language_label, language_name, languages, t, words
from .panel import ConfigPanel, after_change, one_line
from .reminders import (
    MAX_REMINDERS,
    change_timezone,
    parse_repeat,
    parse_start,
    put_reminder,
    repeat_text,
)
from .settings import GuildSettings, Reminder, get_settings, save_settings
from .text import discord_language, guild_language, reminder_text, resolve_mentions, ui_language
from .timeutil import format_duration, is_timezone, normalize, parse_duration, parse_time, parse_times, zone

AUTO = "auto"  # /toadette langue : revenir à la langue du serveur dans Discord
_timezones: list[str] = []


# --- Outils -------------------------------------------------------------------

def command(group: app_commands.Group, key: str) -> Callable[[Any], app_commands.Command]:
    """Ajoute une commande au groupe : noms et descriptions (options comprises) tirés de cmd.<key>.*"""
    def decorator(func: Any) -> app_commands.Command:
        options = list(inspect.signature(func).parameters)[1:]  # Sans interaction
        if options:
            func = app_commands.rename(**{o: L(f"opt.{o}") for o in options})(func)
            func = app_commands.describe(**{o: L(f"cmd.{key}.{o}") for o in options})(func)
        return group.command(name=L(f"cmd.{key}.name"), description=L(f"cmd.{key}.desc"))(func)
    return decorator


def settings_of(interaction: discord.Interaction) -> GuildSettings:
    """Réglages du serveur de la commande."""
    assert interaction.guild_id is not None  # Commandes réservées aux serveurs
    return get_settings(interaction.guild_id)


async def done(interaction: discord.Interaction, settings: GuildSettings, page: str, key: str, **values: Any) -> None:
    """Enregistre, confirme (clé de traduction) et ouvre le panneau sur la page concernée."""
    save_settings(settings)
    lang = ui_language(interaction)
    assert interaction.guild is not None
    await ConfigPanel(interaction.guild, lang, page, f"✅ {t(lang, key, **values)}").open(interaction)
    await after_change(settings, page)


class Refused(app_commands.AppCommandError):
    """Commande refusée : le message (clé de traduction) est montré à la personne par on_command_error."""

    def __init__(self, key: str, **values: Any) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


def command_text(interaction: discord.Interaction, text: str) -> str:
    """Texte saisi dans une commande : "\\n" = retour à la ligne, "@Rôle" = mention."""
    text = text.replace("\\n", "\n").strip()
    return resolve_mentions(interaction.guild, text) if interaction.guild else text


def is_off(value: str) -> bool:
    """« off », « non »… : désactiver (mots de toutes les langues)."""
    return normalize(value) in words("en", "input.off")


def read_time(text: str) -> str:
    """Heure saisie, "HH:MM"."""
    try:
        return parse_time(text)
    except ValueError as e:
        raise Refused("error.time", value=text) from e


def read_duration(text: str, lang: str) -> int:
    """Durée saisie, en minutes."""
    try:
        return parse_duration(text, lang)
    except ValueError as e:
        raise Refused("error.duration", value=text) from e


# --- Groupes et droits -------------------------------------------------------

def require_manager(interaction: discord.Interaction) -> None:
    """Refuse les membres sans « Gérer le serveur »."""
    if not interaction.permissions.manage_guild:
        raise Refused("error.permission")


class SettingsGroup(app_commands.Group):
    """Sous-groupe de réglages : réservé à « Gérer le serveur »."""

    def __init__(self, key: str) -> None:
        super().__init__(name=L(f"cmd.{key}.name"), description=L(f"cmd.{key}.desc"), parent=toadette)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        require_manager(interaction)
        return True


@tree.error
async def on_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    """Explique le refus à la personne (elle seule le voit). Toute autre erreur est journalisée."""
    if not isinstance(error, Refused):
        print(f"Erreur dans la commande {interaction.command and interaction.command.qualified_name} : {error}")
        error = Refused("error.unknown")
    if not interaction.response.is_done():
        text = t(ui_language(interaction), error.key, **error.values)
        await interaction.response.send_message(f"⚠️ {text}", ephemeral=True)


toadette = app_commands.Group(name="toadette", description=L("cmd.desc"), guild_only=True)


@command(toadette, "help")
@app_commands.choices(topic=[app_commands.Choice(name=L(name), value=key) for key, _emoji, name in TOPICS])
async def help_command(
    interaction: discord.Interaction, topic: app_commands.Choice[str] | None = None
) -> None:
    """Aide détaillée, une page par sujet, visible seulement par la personne."""
    lang = ui_language(interaction)
    page = topic.value if topic else "home"
    await interaction.response.send_message(
        embed=help_page(page, lang), view=HelpView(lang, page), ephemeral=True
    )


@command(toadette, "config")
async def config_command(interaction: discord.Interaction) -> None:
    """Ouvre le panneau, visible seulement par la personne."""
    assert interaction.guild is not None
    require_manager(interaction)
    await ConfigPanel(interaction.guild, ui_language(interaction)).open(interaction)


# --- Langue du serveur ----------------------------------------------------------

@command(toadette, "language")
async def language_command(interaction: discord.Interaction, language: str) -> None:
    """Langue des messages publics et automatiques."""
    require_manager(interaction)
    typed = normalize(language)
    chosen = next((code for code in languages() if typed in (code.lower(), language_name(code).lower())), None)
    if chosen is None and typed != AUTO:
        raise Refused("error.language", value=language)
    settings = settings_of(interaction)
    settings.language = chosen
    await done(
        interaction, settings, "language", "done.language", language=language_name(guild_language(settings))
    )


@language_command.autocomplete("language")
async def language_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    """Langues disponibles : cherchées par code, par nom, ou par nom dans la langue de la personne."""
    lang = ui_language(interaction)
    assert interaction.guild_id is not None
    automatic = t(lang, "panel.language.auto", language=language_name(discord_language(interaction.guild_id)))
    # (code, nom affiché, texte où chercher) : « japonais » trouve 日本語
    found = [(AUTO, automatic, automatic)]
    found += [(code, language_name(code), language_label(code, lang)) for code in languages()]
    current = current.strip().lower()
    return [
        app_commands.Choice(name=label[:100], value=code)
        for code, label, search in found if current in search.lower() or current in code.lower()
    ][:25]


# --- /general -----------------------------------------------------------------

general = SettingsGroup("general")


@command(general, "general.timezone")
async def general_timezone(interaction: discord.Interaction, timezone: str) -> None:
    """Fuseau utilisé pour toutes les heures du serveur."""
    if not is_timezone(timezone):
        raise Refused("error.timezone", value=timezone)
    settings = settings_of(interaction)
    change_timezone(settings, timezone)
    await done(interaction, settings, "general", "done.timezone", timezone=timezone)


@command(general, "general.status")
async def general_status(
    interaction: discord.Interaction,
    channel: discord.TextChannel | None = None,
    online: str | None = None,
    offline: str | None = None,
) -> None:
    """Salon et textes des messages d'allumage et d'arrêt."""
    settings = settings_of(interaction)
    status = settings.status
    status.channel_id = channel.id if channel else None
    if online:
        status.online_text = command_text(interaction, online)
    if offline:
        status.offline_text = command_text(interaction, offline)
    if channel:
        await done(interaction, settings, "status", "done.status", channel=channel.mention)
    else:
        await done(interaction, settings, "status", "done.status_off")


@command(general, "general.updates")
async def general_updates(interaction: discord.Interaction, channel: discord.TextChannel | None = None) -> None:
    """Salon des annonces de mise à jour."""
    settings = settings_of(interaction)
    settings.updates.channel_id = channel.id if channel else None
    if channel:
        await done(interaction, settings, "updates", "done.updates", channel=channel.mention)
    else:
        await done(interaction, settings, "updates", "done.updates_off")


@general_timezone.autocomplete("timezone")
async def timezone_autocomplete(
    _interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    """Fuseaux qui contiennent le texte tapé."""
    if not _timezones:
        _timezones.extend(sorted(zoneinfo.available_timezones()))
    current = current.lower().replace(" ", "_")
    return [app_commands.Choice(name=z, value=z) for z in _timezones if current in z.lower()][:25]


# --- Commandes communes à /war et /sq -------------------------------------------

def add_common_commands(group: SettingsGroup, section: str) -> None:
    """Ajoute au groupe les réglages que les wars et les SQ ont en commun (section : "war" ou "sq")."""

    @command(group, "common.polls_time")
    async def polls_time(interaction: discord.Interaction, time: str) -> None:
        hhmm = read_time(time)
        settings = settings_of(interaction)
        settings.polls(section).polls_time = hhmm
        await done(interaction, settings, f"{section}_polls", "done.polls_time", time=hhmm)

    @command(group, "common.categories")
    async def categories(
        interaction: discord.Interaction, sub: bool | None = None, dropped: bool | None = None
    ) -> None:
        settings = settings_of(interaction)
        options = settings.polls(section)
        if sub is not None:
            options.sub = sub
        if dropped is not None:
            options.dropped = dropped
        await done(interaction, settings, f"{section}_polls", "done.categories")

    @command(group, "common.copy_button")
    async def copy_button(interaction: discord.Interaction, active: bool) -> None:
        settings = settings_of(interaction)
        settings.polls(section).copy_button = active
        await done(interaction, settings, f"{section}_polls", "done.copy_on" if active else "done.copy_off")

    @command(group, "common.dropped")
    async def drop_window(interaction: discord.Interaction, duration: str) -> None:
        lang = ui_language(interaction)
        minutes = read_duration(duration, lang)
        settings = settings_of(interaction)
        settings.polls(section).drop_window = minutes
        await done(
            interaction, settings, f"{section}_drops", "done.dropped", window=format_duration(minutes, lang)
        )

    @command(group, "common.dropped_channel")
    async def drop_channel(
        interaction: discord.Interaction, channel: discord.TextChannel | None = None
    ) -> None:
        settings = settings_of(interaction)
        settings.polls(section).drop_channel_id = channel.id if channel else None
        if channel:
            await done(
                interaction, settings, f"{section}_drops", "done.dropped_channel", channel=channel.mention
            )
        else:
            await done(interaction, settings, f"{section}_drops", "done.dropped_channel_off")

    @command(group, "common.reminder_add")
    async def daily_add(interaction: discord.Interaction, time: str, text: str) -> None:
        hhmm = read_time(time)
        settings = settings_of(interaction)
        reminders = settings.daily_reminders(section)
        # Remplace le rappel de la même heure
        kept = [r for r in reminders if r.time != hhmm]
        reminders[:] = sorted([*kept, Reminder(hhmm, command_text(interaction, text))], key=lambda r: r.time)
        await done(interaction, settings, f"{section}_reminders", "done.daily_added", time=hhmm)

    @command(group, "common.reminder_remove")
    async def daily_remove(interaction: discord.Interaction, time: str) -> None:
        settings = settings_of(interaction)
        reminders = settings.daily_reminders(section)
        kept = [r for r in reminders if r.time != time]
        if len(kept) == len(reminders):
            raise Refused("error.no_reminder_at", value=time)
        reminders[:] = kept
        await done(interaction, settings, f"{section}_reminders", "done.daily_removed", time=time)

    @daily_remove.autocomplete("time")
    async def daily_autocomplete(
        interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        settings = settings_of(interaction)
        found = [
            (r.time, reminder_text(settings, r))
            for r in sorted(settings.daily_reminders(section), key=lambda r: r.time)
        ]
        return [
            app_commands.Choice(name=f"{time} — {text.replace(chr(10), ' ')}"[:100], value=time)
            for time, text in found if current in time or current.lower() in text.lower()
        ][:25]


# --- /sq ----------------------------------------------------------------------

sq_group = SettingsGroup("sq")
add_common_commands(sq_group, "sq")


@command(sq_group, "sq.channel")
async def sq_channel(interaction: discord.Interaction, channel: discord.TextChannel | None = None) -> None:
    """Salon où le planning est posté."""
    settings = settings_of(interaction)
    settings.sq.channel_id = channel.id if channel else None
    if channel:
        await done(interaction, settings, "sq", "done.sq", channel=channel.mention)
    else:
        await done(interaction, settings, "sq", "done.sq_off")


@command(sq_group, "sq.authors")
async def sq_authors(interaction: discord.Interaction, authors: str) -> None:
    """Noms d'utilisateur (ou de webhook) autorisés à poster un planning."""
    settings = settings_of(interaction)
    settings.sq.planning_authors = [a.strip() for a in authors.split(",") if a.strip()]
    await done(interaction, settings, "sq_planning", "done.authors")


@command(sq_group, "sq.timings")
async def sq_timings(
    interaction: discord.Interaction,
    lobby: str | None = None,
    deletion: str | None = None,
) -> None:
    """Ouverture et suppression du lobby."""
    settings, lang = settings_of(interaction), ui_language(interaction)
    sq = settings.sq
    # Tout est vérifié avant de modifier quoi que ce soit
    lobby_minutes, cleanup = (read_duration(v, lang) if v else None for v in (lobby, deletion))
    # "0" est une vraie valeur (ex. lobby 0 = pas de lobby) : seul un champ vide ne change rien
    if lobby_minutes is not None:
        sq.lobby_before = lobby_minutes
    if cleanup is not None:
        sq.cleanup_after = cleanup
    await done(
        interaction, settings, "sq_lobby", "done.lobby",
        before=format_duration(sq.lobby_before, lang), after=format_duration(sq.cleanup_after, lang),
    )


@command(sq_group, "sq.registration")
async def sq_registration(interaction: discord.Interaction, link: str | None = None) -> None:
    """Lien donné dans le lobby pour inscrire les squads."""
    settings = settings_of(interaction)
    settings.sq.registration_url = (link or "").strip()
    await done(interaction, settings, "sq_lobby", "done.registration")


@command(sq_group, "sq.clean_time")
async def sq_clean_time(interaction: discord.Interaction, time: str) -> None:
    """Heure à laquelle le salon SQ est vidé chaque jour."""
    settings = settings_of(interaction)
    if is_off(time):
        settings.sq.clean_time = None
        await done(interaction, settings, "sq_polls", "done.sq_clean_off")
        return
    hhmm = read_time(time)
    settings.sq.clean_time = hhmm
    await done(interaction, settings, "sq_polls", "done.sq_clean", time=hhmm)


# --- /war ---------------------------------------------------------------------

war_group = SettingsGroup("war")
add_common_commands(war_group, "war")


@command(war_group, "war.channel")
async def war_channel(interaction: discord.Interaction, channel: discord.TextChannel | None = None) -> None:
    """Salon des sondages et rappels de war."""
    settings = settings_of(interaction)
    settings.war.channel_id = channel.id if channel else None
    if channel:
        await done(interaction, settings, "war", "done.war", channel=channel.mention)
    else:
        await done(interaction, settings, "war", "done.war_off")


@command(war_group, "war.title")
async def war_title(interaction: discord.Interaction, title: str) -> None:
    """Titre affiché avant l'heure : « War 20 »."""
    settings = settings_of(interaction)
    settings.war.title = title.strip()[:50] or "War"
    await done(interaction, settings, "war_polls", "done.title", title=settings.war.title)


@command(war_group, "war.times")
async def war_times(interaction: discord.Interaction, times: str) -> None:
    """Une war (et un sondage) par horaire."""
    try:
        hours = parse_times(times)
    except ValueError as e:
        raise Refused("error.times", value=times) from e
    settings = settings_of(interaction)
    settings.war.hours = hours
    await done(interaction, settings, "war_polls", "done.times", times=", ".join(hours))


@command(war_group, "war.missing")
async def war_missing(
    interaction: discord.Interaction,
    time: str | None = None,
    players: app_commands.Range[int, 1, 99] | None = None,
    max_missing: app_commands.Range[int, 1, 99] | None = None,
    message: str | None = None,
) -> None:
    """Heure, taille d'équipe, seuil et texte du message des joueurs manquants."""
    settings = settings_of(interaction)
    war = settings.war
    if time:
        war.missing_time = None if is_off(time) else read_time(time)
    if players:
        war.team_size = players
    if max_missing:
        war.max_missing = max_missing
    if message:
        war.missing_text = command_text(interaction, message)
    await done(interaction, settings, "war_missing", "done.missing")


# --- /war : line-up -------------------------------------------------------------

VoiceLike = discord.VoiceChannel | discord.StageChannel


@command(war_group, "war.lineup_channel")
async def lineup_channel(interaction: discord.Interaction, channel: discord.TextChannel | None = None) -> None:
    """Salon où le staff poste la line-up (LU / SUB)."""
    settings = settings_of(interaction)
    settings.lineup.channel_id = channel.id if channel else None
    if channel:
        await done(interaction, settings, "lineup", "done.lineup", channel=channel.mention)
    else:
        await done(interaction, settings, "lineup", "done.lineup_off")


@command(war_group, "war.lineup_voice")
async def lineup_voices(
    interaction: discord.Interaction,
    voice1: VoiceLike,
    voice2: VoiceLike | None = None,
    voice3: VoiceLike | None = None,
) -> None:
    """Vocaux où les joueurs de la line-up doivent être (remplace la liste)."""
    settings = settings_of(interaction)
    voices = [v for v in (voice1, voice2, voice3) if v is not None]
    settings.lineup.voice_ids = list(dict.fromkeys(v.id for v in voices))
    await done(interaction, settings, "lineup", "done.voices", channels=" ".join(v.mention for v in voices))


@command(war_group, "war.lineup_settings")
async def lineup_options(
    interaction: discord.Interaction,
    delay: str | None = None,
    default_time: str | None = None,
    message: str | None = None,
) -> None:
    """Délai de vérification, heure par défaut et message."""
    settings = settings_of(interaction)
    lineup = settings.lineup
    before = read_duration(delay, ui_language(interaction)) if delay else None
    if before is not None and before < 1:
        raise Refused("error.delay")
    default = None if not default_time or is_off(default_time) else read_time(default_time)
    if before is not None:
        lineup.check_before = before
    if default_time:
        lineup.default_time = default
    if message:
        lineup.text = command_text(interaction, message)
    await done(interaction, settings, "lineup", "done.lineup_settings")


# --- /rappel --------------------------------------------------------------------

reminder_group = SettingsGroup("reminder")
REPEAT_SUGGESTIONS = ("never", "day", "week", "two_weeks", "month")


@command(reminder_group, "reminder.add")
async def reminder_add(
    interaction: discord.Interaction,
    channel: discord.TextChannel,
    time: str,
    text: str,
    day: str = "",
    repeat: str = "",
) -> None:
    """Ajoute un rappel libre."""
    settings, lang = settings_of(interaction), ui_language(interaction)
    if len(settings.reminders) >= MAX_REMINDERS:
        raise Refused("error.too_many", max=MAX_REMINDERS)
    try:
        frequency = parse_repeat(repeat, lang)
    except ValueError as e:
        raise Refused("error.repeat", value=repeat) from e
    try:
        start = parse_start(day, time, datetime.datetime.now(zone(settings.timezone)), lang)
    except (ValueError, OverflowError) as e:
        raise Refused("error.start", value=f"{day} {time}".strip()) from e
    content = command_text(interaction, text)
    if not content:
        raise Refused("error.empty")
    reminder = put_reminder(settings, channel.id, content, start, frequency)
    await done(
        interaction, settings, "reminders", "done.reminder",
        time=f"<t:{reminder.next_at}:F>", channel=channel.mention,
    )


@reminder_add.autocomplete("repeat")
async def repeat_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Fréquences courantes (toute autre est acceptée)."""
    current, lang = current.lower(), ui_language(interaction)
    found = [(t(lang, f"suggest.{key}"), t(lang, f"suggest.{key}.value")) for key in REPEAT_SUGGESTIONS]
    return [
        app_commands.Choice(name=label, value=value)
        for label, value in found if current in label.lower() or current in value
    ]


@command(reminder_group, "reminder.remove")
async def reminder_remove(interaction: discord.Interaction, reminder: int) -> None:
    """Retire un rappel libre."""
    settings = settings_of(interaction)
    kept = [r for r in settings.reminders if r.id != reminder]
    if len(kept) == len(settings.reminders):
        raise Refused("error.no_reminder", value=reminder)
    settings.reminders = kept
    await done(interaction, settings, "reminders", "done.reminder_removed")


@reminder_remove.autocomplete("reminder")
async def reminder_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    """Rappels prévus."""
    settings, lang = settings_of(interaction), ui_language(interaction)
    labels = []
    for r in settings.reminders:
        # Un <t:…> ne s'affiche pas ici : date écrite dans l'ordre de la langue
        when = datetime.datetime.fromtimestamp(r.next_at, zone(settings.timezone))
        date = f"{when.strftime(t(lang, 'format.date_short'))} {when:%H:%M}"
        labels.append((f"{date} ({repeat_text(r, lang)}) — {one_line(r.text, 60)}"[:100], r.id))
    return [app_commands.Choice(name=n, value=i) for n, i in labels if current.lower() in n.lower()][:25]


@command(reminder_group, "reminder.list")
async def reminder_list(interaction: discord.Interaction) -> None:
    """Affiche les rappels libres."""
    assert interaction.guild is not None
    await ConfigPanel(interaction.guild, ui_language(interaction), "reminders").open(interaction)


# --- /nettoyage ---------------------------------------------------------------

purge_group = SettingsGroup("purge")


@command(purge_group, "purge.add")
async def purge_add(interaction: discord.Interaction, channel: discord.TextChannel) -> None:
    """Ajoute un salon au nettoyage."""
    settings = settings_of(interaction)
    if channel.id not in settings.purge.channel_ids:
        settings.purge.channel_ids.append(channel.id)
    await done(interaction, settings, "purge", "done.purge_added", channel=channel.mention)


@command(purge_group, "purge.remove")
async def purge_remove(interaction: discord.Interaction, channel: discord.TextChannel) -> None:
    """Retire un salon du nettoyage."""
    settings = settings_of(interaction)
    if channel.id not in settings.purge.channel_ids:
        raise Refused("error.not_purged", channel=channel.mention)
    settings.purge.channel_ids.remove(channel.id)
    await done(interaction, settings, "purge", "done.purge_removed", channel=channel.mention)


@command(purge_group, "purge.time")
async def purge_time(interaction: discord.Interaction, time: str) -> None:
    """Heure du nettoyage quotidien."""
    settings = settings_of(interaction)
    if is_off(time):
        settings.purge.time = None
        await done(interaction, settings, "purge", "done.purge_off")
        return
    hhmm = read_time(time)
    settings.purge.time = hhmm
    await done(interaction, settings, "purge", "done.purge_time", time=hhmm)


tree.add_command(toadette)
