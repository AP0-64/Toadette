"""Commandes slash, toutes sous /toadette (aucun conflit avec les commandes d'autres bots).

/toadette help est ouvert à tous. /toadette config et les réglages sont réservés
aux membres qui ont « Gérer le serveur » : vérifié par le bot, car Discord ne
règle les permissions par défaut que pour /toadette en entier.
"""
import datetime
import zoneinfo

import discord
from discord import app_commands

from .client import tree
from .help import TOPICS, HelpView, help_page
from .panel import ConfigPanel, after_change, one_line
from .reminders import (
    MAX_REMINDERS,
    change_timezone,
    parse_repeat,
    parse_start,
    put_reminder,
    repeat_text,
)
from .settings import LANGUAGES, GuildSettings, PollSettings, Reminder, get_settings, save_settings
from .text import resolve_mentions, tr, ui_language
from .timeutil import format_duration, is_timezone, parse_duration, parse_time, parse_times, zone

LANGUAGE_CHOICES = [app_commands.Choice(name=label, value=value) for value, label in LANGUAGES.items()]
OFF_WORDS = {"off", "non", "aucun", "none", "désactivé", "desactive"}
_timezones: list[str] = []


# --- Outils -------------------------------------------------------------------

def settings_of(interaction: discord.Interaction) -> GuildSettings:
    """Réglages du serveur de la commande."""
    assert interaction.guild_id is not None  # Commandes réservées aux serveurs
    return get_settings(interaction.guild_id)


async def done(
    interaction: discord.Interaction, settings: GuildSettings, page: str, french: str, english: str
) -> None:
    """Enregistre, confirme et ouvre le panneau sur la page concernée."""
    save_settings(settings)
    lang = ui_language(interaction)
    assert interaction.guild is not None
    await ConfigPanel(interaction.guild, lang, page, f"✅ {tr(lang, french, english)}").open(interaction)
    await after_change(settings, page)


async def fail(interaction: discord.Interaction, french: str, english: str) -> None:
    """Erreur visible seulement par la personne."""
    lang = ui_language(interaction)
    await interaction.response.send_message(f"⚠️ {tr(lang, french, english)}", ephemeral=True)


def command_text(interaction: discord.Interaction, text: str) -> str:
    """Texte saisi dans une commande : "\\n" = retour à la ligne, "@Rôle" = mention."""
    text = text.replace("\\n", "\n").strip()
    return resolve_mentions(interaction.guild, text) if interaction.guild else text


def set_reminder(reminders: list[Reminder], hhmm: str, text: str) -> list[Reminder]:
    """Ajoute le message (remplace celui de la même heure), trié par heure."""
    kept = [r for r in reminders if r.time != hhmm]
    return sorted([*kept, Reminder(hhmm, text)], key=lambda r: r.time)


def reminder_choices(reminders: list[Reminder], current: str) -> list[app_commands.Choice[str]]:
    """Autocomplétion : heures des messages existants."""
    return [
        app_commands.Choice(name=f"{r.time} — {r.text.replace(chr(10), ' ')}"[:100], value=r.time)
        for r in sorted(reminders, key=lambda r: r.time)
        if current in r.time or current.lower() in r.text.lower()
    ][:25]


def is_off(value: str) -> bool:
    """« off », « non »… : désactiver."""
    return value.strip().lower() in OFF_WORDS


# --- Réglages communs aux sondages de war et de SQ ------------------------------

def poll_settings(settings: GuildSettings, section: str) -> PollSettings:
    """Réglages des sondages de la section ("war" ou "sq")."""
    return settings.war if section == "war" else settings.sq


async def set_categories(
    interaction: discord.Interaction, section: str, sub: bool | None, dropped: bool | None
) -> None:
    """Active ou désactive Can sub et Dropped."""
    settings = settings_of(interaction)
    options = poll_settings(settings, section)
    if sub is not None:
        options.sub = sub
    if dropped is not None:
        options.dropped = dropped
    await done(interaction, settings, f"{section}_polls", "Catégories modifiées.", "Categories updated.")


async def set_copy_button(interaction: discord.Interaction, section: str, active: bool) -> None:
    """Affiche ou cache le bouton Copier (aussi sur les sondages déjà postés)."""
    settings = settings_of(interaction)
    poll_settings(settings, section).copy_button = active
    await done(
        interaction, settings, f"{section}_polls",
        "Bouton Copier activé." if active else "Bouton Copier désactivé.",
        "Copy button on." if active else "Copy button off.",
    )


async def set_drop_channel(
    interaction: discord.Interaction, section: str, channel: discord.TextChannel | None
) -> None:
    """Salon où le staff reçoit chaque drop avec sa raison."""
    settings = settings_of(interaction)
    poll_settings(settings, section).drop_channel_id = channel.id if channel else None
    if channel:
        await done(
            interaction, settings, f"{section}_drops",
            f"Les drops et leur raison seront envoyés dans {channel.mention}.",
            f"Drops and their reason will be sent to {channel.mention}.",
        )
    else:
        await done(interaction, settings, f"{section}_drops", "Plus de raison demandée pour les drops.", "No more reason asked for drops.")


async def set_drop_window(interaction: discord.Interaction, section: str, duration: str) -> None:
    """Fenêtre avant l'event où passer à ❌ compte comme Dropped."""
    try:
        minutes = parse_duration(duration)
    except ValueError:
        await fail(interaction, f"Durée invalide : `{duration}`.", f"Invalid duration: `{duration}`.")
        return
    settings = settings_of(interaction)
    poll_settings(settings, section).drop_window = minutes
    await done(
        interaction, settings, f"{section}_drops",
        f"Dropped si ❌ à moins de {format_duration(minutes)}.",
        f"Dropped if ❌ less than {format_duration(minutes)} before.",
    )


# --- Groupes et droits -------------------------------------------------------

def can_manage(interaction: discord.Interaction) -> bool:
    """La personne a-t-elle « Gérer le serveur » ?"""
    return interaction.permissions.manage_guild


async def refuse(interaction: discord.Interaction) -> None:
    """Réponse aux membres sans « Gérer le serveur »."""
    await fail(
        interaction,
        "Il faut la permission « Gérer le serveur » pour changer les réglages de Toadette.",
        "You need the \"Manage Server\" permission to change Toadette's settings.",
    )


class SettingsGroup(app_commands.Group):
    """Sous-groupe de réglages : réservé à « Gérer le serveur »."""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if can_manage(interaction):
            return True
        await refuse(interaction)
        return False


@tree.error
async def on_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    """Refus déjà expliqué par interaction_check : rien à afficher. Le reste est journalisé."""
    if isinstance(error, app_commands.CheckFailure):
        return
    print(f"Erreur dans la commande {interaction.command and interaction.command.qualified_name} : {error}")
    if not interaction.response.is_done():
        await fail(interaction, "Une erreur est survenue.", "Something went wrong.")


toadette = app_commands.Group(
    name="toadette", description="Toadette : aide et réglages / help and settings", guild_only=True,
)


HELP_CHOICES = [
    app_commands.Choice(name=(french if french == english else f"{french} / {english}")[:100], value=key)
    for key, _emoji, french, english, *_ in TOPICS
]


@toadette.command(name="help", description="Ce que fait Toadette et ses commandes / What Toadette does")
@app_commands.describe(sujet="Partie à afficher (sinon l'accueil) / Part to show (home otherwise)")
@app_commands.choices(sujet=HELP_CHOICES)
async def help_command(
    interaction: discord.Interaction, sujet: app_commands.Choice[str] | None = None
) -> None:
    """Aide détaillée, une page par sujet, visible seulement par la personne."""
    lang = ui_language(interaction)
    topic = sujet.value if sujet else "home"
    await interaction.response.send_message(
        embed=help_page(topic, lang), view=HelpView(lang, topic), ephemeral=True
    )


@toadette.command(name="config", description="Panneau de réglages de Toadette / Toadette settings panel")
async def config_command(interaction: discord.Interaction) -> None:
    """Ouvre le panneau, visible seulement par la personne."""
    assert interaction.guild is not None
    if not can_manage(interaction):
        await refuse(interaction)
        return
    await ConfigPanel(interaction.guild, ui_language(interaction)).open(interaction)


# --- /general -----------------------------------------------------------------

general = SettingsGroup(
    name="general", description="Réglages généraux / General settings", parent=toadette,
)


@general.command(name="fuseau", description="Fuseau horaire du serveur / Server time zone")
@app_commands.describe(fuseau="ex. Europe/Paris, America/New_York")
async def general_timezone(interaction: discord.Interaction, fuseau: str) -> None:
    """Fuseau utilisé pour toutes les heures du serveur."""
    if not is_timezone(fuseau):
        await fail(interaction, f"Fuseau inconnu : `{fuseau}`.", f"Unknown time zone: `{fuseau}`.")
        return
    settings = settings_of(interaction)
    change_timezone(settings, fuseau)
    await done(interaction, settings, "general", f"Fuseau : `{fuseau}`", f"Time zone: `{fuseau}`")


@general.command(name="statut", description="Messages quand le bot s'allume / s'éteint / Start & stop messages")
@app_commands.rename(en_ligne="allumage", hors_ligne="arret")
@app_commands.describe(
    salon="Salon des messages (vide = aucun message) / Channel (empty = none)",
    en_ligne="Message quand le bot s'allume / When the bot starts",
    hors_ligne="Message quand le bot s'éteint / When the bot stops",
)
async def general_status(
    interaction: discord.Interaction,
    salon: discord.TextChannel | None = None,
    en_ligne: str | None = None,
    hors_ligne: str | None = None,
) -> None:
    """Salon et textes des messages d'allumage et d'arrêt."""
    settings = settings_of(interaction)
    status = settings.status
    status.channel_id = salon.id if salon else None
    if en_ligne:
        status.online_text = command_text(interaction, en_ligne)
    if hors_ligne:
        status.offline_text = command_text(interaction, hors_ligne)
    if salon:
        await done(
            interaction, settings, "status",
            f"Messages d'allumage et d'arrêt dans {salon.mention}.",
            f"Start and stop messages in {salon.mention}.",
        )
    else:
        await done(interaction, settings, "status", "Plus de message d'allumage ni d'arrêt.", "No more start or stop messages.")


@general.command(name="mises-a-jour", description="Salon des annonces de mise à jour / Update announcements")
@app_commands.describe(
    salon="Salon des annonces (vide = aucune annonce) / Channel (empty = none)",
    langue="Langue des annonces / Announcement language",
)
@app_commands.choices(langue=LANGUAGE_CHOICES)
async def general_updates(
    interaction: discord.Interaction,
    salon: discord.TextChannel | None = None,
    langue: app_commands.Choice[str] | None = None,
) -> None:
    """Salon et langue des annonces de mise à jour."""
    settings = settings_of(interaction)
    settings.updates.channel_id = salon.id if salon else None
    if langue:
        settings.updates.language = langue.value
    if salon:
        await done(
            interaction, settings, "updates",
            f"Mises à jour annoncées dans {salon.mention}.", f"Updates announced in {salon.mention}.",
        )
    else:
        await done(interaction, settings, "updates", "Plus d'annonce de mise à jour.", "No more update announcements.")


@general_timezone.autocomplete("fuseau")
async def timezone_autocomplete(
    _interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    """Fuseaux qui contiennent le texte tapé."""
    if not _timezones:
        _timezones.extend(sorted(zoneinfo.available_timezones()))
    current = current.lower().replace(" ", "_")
    return [app_commands.Choice(name=z, value=z) for z in _timezones if current in z.lower()][:25]


# --- /sq ----------------------------------------------------------------------

sq_group = SettingsGroup(name="sq", description="Réglages des SQ / SQ settings", parent=toadette)


@sq_group.command(name="salon", description="Salon des SQ (vide = désactiver) / SQ channel (empty = off)")
async def sq_channel(interaction: discord.Interaction, salon: discord.TextChannel | None = None) -> None:
    """Salon où le planning est posté."""
    settings = settings_of(interaction)
    settings.sq.channel_id = salon.id if salon else None
    if salon:
        await done(interaction, settings, "sq", f"Salon SQ : {salon.mention}", f"SQ channel: {salon.mention}")
    else:
        await done(interaction, settings, "sq", "SQ désactivées.", "SQ turned off.")


@sq_group.command(name="langue", description="Langue des SQ et des lobbies / SQ language")
@app_commands.choices(langue=LANGUAGE_CHOICES)
async def sq_language(interaction: discord.Interaction, langue: app_commands.Choice[str]) -> None:
    """Langue des lobbies et du bouton Copier."""
    settings = settings_of(interaction)
    settings.sq.language = langue.value
    await done(interaction, settings, "sq_channel", f"Langue : {langue.name}", f"Language: {langue.name}")


@sq_group.command(name="auteurs", description="Qui peut poster le planning / Who can post the schedule")
@app_commands.describe(auteurs="Noms d'utilisateur séparés par des virgules / Usernames, comma separated")
async def sq_authors(interaction: discord.Interaction, auteurs: str) -> None:
    """Noms d'utilisateur (ou de webhook) autorisés à poster un planning."""
    settings = settings_of(interaction)
    settings.sq.planning_authors = [a.strip() for a in auteurs.split(",") if a.strip()]
    await done(interaction, settings, "sq_planning", "Auteurs du planning modifiés.", "Schedule authors updated.")


@sq_group.command(name="delais", description="Ouverture et suppression du lobby / Lobby timings")
@app_commands.describe(
    lobby="Avant l'event, ex. 1h / Before the event",
    suppression="Après le début, ex. 4h / After the start",
)
async def sq_timings(
    interaction: discord.Interaction,
    lobby: str | None = None,
    suppression: str | None = None,
) -> None:
    """Ouverture et suppression du lobby."""
    settings = settings_of(interaction)
    sq = settings.sq
    try:
        # Tout est vérifié avant de modifier quoi que ce soit
        lobby_minutes, cleanup = (parse_duration(v) if v else None for v in (lobby, suppression))
    except ValueError:
        await fail(interaction, "Durée invalide. Exemples : 24h, 1h30, 90m.", "Invalid duration. Examples: 24h, 1h30, 90m.")
        return
    # "0" est une vraie valeur (ex. lobby 0 = pas de lobby) : seul un champ vide ne change rien
    if lobby_minutes is not None:
        sq.lobby_before = lobby_minutes
    if cleanup is not None:
        sq.cleanup_after = cleanup
    await done(
        interaction, settings, "sq_lobby",
        f"Lobby ouvert {format_duration(sq.lobby_before)} avant, supprimé {format_duration(sq.cleanup_after)} après.",
        f"Lobby opened {format_duration(sq.lobby_before)} before, deleted {format_duration(sq.cleanup_after)} after.",
    )


@sq_group.command(name="inscription", description="Lien du salon d'inscription (vide = aucun) / Registration link")
async def sq_registration(interaction: discord.Interaction, lien: str | None = None) -> None:
    """Lien donné dans le lobby pour inscrire les squads."""
    settings = settings_of(interaction)
    settings.sq.registration_url = (lien or "").strip()
    await done(interaction, settings, "sq_lobby", "Lien d'inscription modifié.", "Registration link updated.")


@sq_group.command(name="rappel-ajouter", description="Rappel quotidien / Daily reminder")
@app_commands.describe(heure="ex. 9h, 16:00", texte="ex. @Lounge — \\n = retour à la ligne / line break")
async def sq_reminder_add(interaction: discord.Interaction, heure: str, texte: str) -> None:
    """Ajoute (ou remplace) le rappel de cette heure."""
    try:
        hhmm = parse_time(heure)
    except ValueError:
        await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
        return
    settings = settings_of(interaction)
    settings.sq.pings = set_reminder(settings.sq.pings, hhmm, command_text(interaction, texte))
    await done(interaction, settings, "sq_reminders", f"Rappel de {hhmm} enregistré.", f"{hhmm} reminder saved.")


@sq_group.command(name="heure-nettoyage", description="Heure où le salon SQ est vidé (off = jamais) / Cleanup time")
@app_commands.describe(heure="ex. 23:30, ou off (épinglés gardés / pinned kept)")
async def sq_clean_time(interaction: discord.Interaction, heure: str) -> None:
    """Heure à laquelle le salon SQ est vidé chaque jour."""
    settings = settings_of(interaction)
    if is_off(heure):
        settings.sq.clean_time = None
        await done(interaction, settings, "sq_polls", "Le salon SQ ne sera plus vidé.", "The SQ channel won't be emptied.")
        return
    try:
        settings.sq.clean_time = parse_time(heure)
    except ValueError:
        await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
        return
    await done(
        interaction, settings, "sq_polls",
        f"Salon SQ vidé à {settings.sq.clean_time}.", f"SQ channel emptied at {settings.sq.clean_time}.",
    )


@sq_group.command(name="heure-sondages", description="Heure des sondages du jour / Poll time")
@app_commands.describe(heure="ex. 23:35 (sondages des SQ des 24h suivantes)")
async def sq_polls_time(interaction: discord.Interaction, heure: str) -> None:
    """Heure à laquelle les sondages des 24h suivantes sont postés."""
    try:
        hhmm = parse_time(heure)
    except ValueError:
        await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
        return
    settings = settings_of(interaction)
    settings.sq.polls_time = hhmm
    await done(interaction, settings, "sq_polls", f"Sondages postés à {hhmm}.", f"Polls posted at {hhmm}.")


@sq_group.command(name="categories", description="Activer ❕ Can sub / ✖️ Dropped / Turn on or off")
async def sq_categories(
    interaction: discord.Interaction, sub: bool | None = None, dropped: bool | None = None
) -> None:
    """Catégories des sondages SQ."""
    await set_categories(interaction, "sq", sub, dropped)


@sq_group.command(name="dropped", description="Délai du Dropped (ex. 2h) / Dropped window")
async def sq_dropped(interaction: discord.Interaction, duree: str) -> None:
    """Délai du Dropped des SQ."""
    await set_drop_window(interaction, "sq", duree)


@sq_group.command(name="dropped-salon", description="Salon des drops et de leur raison / Drops channel")
@app_commands.describe(salon="Salon du staff (vide = pas de raison demandée) / Staff channel (empty = no reason)")
async def sq_drop_channel(interaction: discord.Interaction, salon: discord.TextChannel | None = None) -> None:
    """Salon des drops de SQ."""
    await set_drop_channel(interaction, "sq", salon)


@sq_group.command(name="bouton-copier", description="Bouton Copier sous les sondages / Copy button")
async def sq_copy_button(interaction: discord.Interaction, actif: bool) -> None:
    """Bouton Copier des sondages SQ."""
    await set_copy_button(interaction, "sq", actif)


@sq_group.command(name="rappel-retirer", description="Supprime un rappel / Remove a reminder")
async def sq_reminder_remove(interaction: discord.Interaction, heure: str) -> None:
    """Retire le rappel de cette heure."""
    settings = settings_of(interaction)
    before = len(settings.sq.pings)
    settings.sq.pings = [p for p in settings.sq.pings if p.time != heure]
    if len(settings.sq.pings) == before:
        await fail(interaction, f"Aucun rappel à `{heure}`.", f"No reminder at `{heure}`.")
        return
    await done(interaction, settings, "sq_reminders", f"Rappel de {heure} supprimé.", f"{heure} reminder removed.")


@sq_reminder_remove.autocomplete("heure")
async def sq_reminder_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Rappels existants."""
    return reminder_choices(settings_of(interaction).sq.pings, current)


# --- /war ---------------------------------------------------------------------

war_group = SettingsGroup(name="war", description="Réglages des wars / War settings", parent=toadette)


@war_group.command(name="salon", description="Salon des wars (vide = désactiver) / War channel (empty = off)")
async def war_channel(interaction: discord.Interaction, salon: discord.TextChannel | None = None) -> None:
    """Salon des sondages et rappels de war."""
    settings = settings_of(interaction)
    settings.war.channel_id = salon.id if salon else None
    if salon:
        await done(interaction, settings, "war", f"Salon des wars : {salon.mention}", f"War channel: {salon.mention}")
    else:
        await done(interaction, settings, "war", "Wars désactivées.", "Wars turned off.")


@war_group.command(name="langue", description="Langue du bouton Copier / Copy button language")
@app_commands.choices(langue=LANGUAGE_CHOICES)
async def war_language(interaction: discord.Interaction, langue: app_commands.Choice[str]) -> None:
    """Langue du bouton Copier et de ses messages."""
    settings = settings_of(interaction)
    settings.war.language = langue.value
    await done(interaction, settings, "war_channel", f"Langue : {langue.name}", f"Language: {langue.name}")


@war_group.command(name="titre", description="Titre des sondages (ex. War) / Poll title")
async def war_title(interaction: discord.Interaction, titre: str) -> None:
    """Titre affiché avant l'heure : « War 20 »."""
    settings = settings_of(interaction)
    settings.war.title = titre.strip()[:50] or "War"
    await done(interaction, settings, "war_polls", f"Titre : {settings.war.title}", f"Title: {settings.war.title}")


@war_group.command(name="horaires", description="Horaires des wars / War times")
@app_commands.describe(heures="ex. 20 21 22 23 ou 20h30 21h30")
async def war_hours(interaction: discord.Interaction, heures: str) -> None:
    """Une war (et un sondage) par horaire."""
    try:
        hours = parse_times(heures)
    except ValueError:
        await fail(interaction, f"Horaires invalides : `{heures}`.", f"Invalid times: `{heures}`.")
        return
    settings = settings_of(interaction)
    settings.war.hours = hours
    await done(interaction, settings, "war_polls", f"Horaires : {', '.join(hours)}", f"Times: {', '.join(hours)}")


@war_group.command(name="heure-sondages", description="Heure de publication des sondages / Poll time")
@app_commands.describe(heure="ex. 23:35 (sondages des wars des 24h suivantes)")
async def war_polls_time(interaction: discord.Interaction, heure: str) -> None:
    """Heure à laquelle les sondages des 24h suivantes sont postés."""
    try:
        hhmm = parse_time(heure)
    except ValueError:
        await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
        return
    settings = settings_of(interaction)
    settings.war.polls_time = hhmm
    await done(interaction, settings, "war_polls", f"Sondages postés à {hhmm}.", f"Polls posted at {hhmm}.")


@war_group.command(name="rappel-ajouter", description="Rappel quotidien / Daily reminder")
@app_commands.describe(heure="ex. 9h, 13:00", texte="ex. Oubliez pas de voter\\n@Membres")
async def war_reminder_add(interaction: discord.Interaction, heure: str, texte: str) -> None:
    """Ajoute (ou remplace) le rappel de cette heure."""
    try:
        hhmm = parse_time(heure)
    except ValueError:
        await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
        return
    settings = settings_of(interaction)
    settings.war.reminders = set_reminder(settings.war.reminders, hhmm, command_text(interaction, texte))
    await done(interaction, settings, "war_reminders", f"Rappel de {hhmm} enregistré.", f"{hhmm} reminder saved.")


@war_group.command(name="rappel-retirer", description="Supprime un rappel / Remove a reminder")
async def war_reminder_remove(interaction: discord.Interaction, heure: str) -> None:
    """Retire le rappel de cette heure."""
    settings = settings_of(interaction)
    before = len(settings.war.reminders)
    settings.war.reminders = [r for r in settings.war.reminders if r.time != heure]
    if len(settings.war.reminders) == before:
        await fail(interaction, f"Aucun rappel à `{heure}`.", f"No reminder at `{heure}`.")
        return
    await done(interaction, settings, "war_reminders", f"Rappel de {heure} supprimé.", f"{heure} reminder removed.")


@war_reminder_remove.autocomplete("heure")
async def war_reminder_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Rappels existants."""
    return reminder_choices(settings_of(interaction).war.reminders, current)


@war_group.command(name="manquants", description="Message des joueurs manquants / Missing players message")
@app_commands.describe(
    heure="ex. 17h, ou off pour désactiver / or off",
    joueurs="Joueurs par équipe (6) / Players per team",
    max_manquants="Signalé s'il manque au plus… (3) / Reported if at most… missing",
    message="{manquants} = la liste, ex. {manquants}\\n@Membres",
)
async def war_missing(
    interaction: discord.Interaction,
    heure: str | None = None,
    joueurs: app_commands.Range[int, 1, 99] | None = None,
    max_manquants: app_commands.Range[int, 1, 99] | None = None,
    message: str | None = None,
) -> None:
    """Heure, taille d'équipe, seuil et texte du message des joueurs manquants."""
    settings = settings_of(interaction)
    war = settings.war
    if heure:
        if is_off(heure):
            war.missing_time = None
        else:
            try:
                war.missing_time = parse_time(heure)
            except ValueError:
                await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
                return
    if joueurs:
        war.team_size = joueurs
    if max_manquants:
        war.max_missing = max_manquants
    if message:
        war.missing_text = command_text(interaction, message)
    await done(interaction, settings, "war_missing", "Joueurs manquants modifiés.", "Missing players updated.")


@war_group.command(name="bouton-copier", description="Bouton Copier sous les sondages / Copy button")
async def war_copy_button(interaction: discord.Interaction, actif: bool) -> None:
    """Bouton Copier des sondages de war."""
    await set_copy_button(interaction, "war", actif)


@war_group.command(name="dropped-salon", description="Salon des drops et de leur raison / Drops channel")
@app_commands.describe(salon="Salon du staff (vide = pas de raison demandée) / Staff channel (empty = no reason)")
async def war_drop_channel(interaction: discord.Interaction, salon: discord.TextChannel | None = None) -> None:
    """Salon des drops de war."""
    await set_drop_channel(interaction, "war", salon)


@war_group.command(name="dropped", description="Délai du Dropped (ex. 2h) / Dropped window")
@app_commands.describe(duree="Un ✅/❕ qui passe à ❌ à moins de cette durée de la war est Dropped")
async def war_dropped(interaction: discord.Interaction, duree: str) -> None:
    """Délai du Dropped des wars."""
    await set_drop_window(interaction, "war", duree)


@war_group.command(name="categories", description="Activer ❕ Can sub / ✖️ Dropped / Turn on or off")
async def war_categories(
    interaction: discord.Interaction, sub: bool | None = None, dropped: bool | None = None
) -> None:
    """Catégories des sondages de war."""
    await set_categories(interaction, "war", sub, dropped)


# --- /war : line-up -------------------------------------------------------------

VoiceLike = discord.VoiceChannel | discord.StageChannel


@war_group.command(name="lineup-salon", description="Salon de la line-up (vide = désactiver) / Line-up channel")
async def lineup_channel(interaction: discord.Interaction, salon: discord.TextChannel | None = None) -> None:
    """Salon où le staff poste la line-up (LU / SUB)."""
    settings = settings_of(interaction)
    settings.lineup.channel_id = salon.id if salon else None
    if salon:
        await done(interaction, settings, "lineup", f"Salon de la line-up : {salon.mention}", f"Line-up channel: {salon.mention}")
    else:
        await done(interaction, settings, "lineup", "Line-up désactivée.", "Line-up turned off.")


@war_group.command(name="lineup-vocaux", description="Vocaux de la war / War voice channels")
async def lineup_voices(
    interaction: discord.Interaction,
    vocal1: VoiceLike,
    vocal2: VoiceLike | None = None,
    vocal3: VoiceLike | None = None,
) -> None:
    """Vocaux où les joueurs de la line-up doivent être (remplace la liste)."""
    settings = settings_of(interaction)
    voices = [v for v in (vocal1, vocal2, vocal3) if v is not None]
    settings.lineup.voice_ids = list(dict.fromkeys(v.id for v in voices))
    names = " ".join(v.mention for v in voices)
    await done(interaction, settings, "lineup", f"Vocaux : {names}", f"Voice channels: {names}")


@war_group.command(name="lineup-reglages", description="Line-up : délai, heure par défaut, message / Timing, message")
@app_commands.rename(heure_defaut="heure-defaut")
@app_commands.describe(
    delai="Vérification avant la war, ex. 9m / Check before the war",
    heure_defaut="Heure si la line-up n'en donne pas, ex. 21h, ou off / Time if none",
    message="{sub} = le sub pingé, {heure} = l'heure de la war, \\n = retour à la ligne",
)
async def lineup_options(
    interaction: discord.Interaction,
    delai: str | None = None,
    heure_defaut: str | None = None,
    message: str | None = None,
) -> None:
    """Délai de vérification, heure par défaut et message."""
    settings = settings_of(interaction)
    lineup = settings.lineup
    try:
        before = parse_duration(delai) if delai else None
        if before is not None and before < 1:
            raise ValueError
        default = None if not heure_defaut or is_off(heure_defaut) else parse_time(heure_defaut)
    except ValueError:
        await fail(interaction, "Durée ou heure invalide. Exemples : 9m ; 21h.", "Invalid duration or time. Examples: 9m; 21h.")
        return
    if before is not None:
        lineup.check_before = before
    if heure_defaut:
        lineup.default_time = default
    if message:
        lineup.text = command_text(interaction, message)
    await done(interaction, settings, "lineup", "Line-up modifiée.", "Line-up updated.")


# --- /rappel --------------------------------------------------------------------

reminder_group = SettingsGroup(
    name="rappel", description="Rappels libres, répétés ou non / Custom reminders", parent=toadette,
)
REPEAT_SUGGESTIONS = [
    ("non", "Une seule fois / Once"),
    ("1 jour", "Tous les jours / Every day"),
    ("1 semaine", "Toutes les semaines / Every week"),
    ("2 semaines", "Toutes les 2 semaines / Every 2 weeks"),
    ("1 mois", "Tous les mois / Every month"),
]


@reminder_group.command(name="ajouter", description="Programmer un message / Schedule a message")
@app_commands.describe(
    salon="Salon du message / Channel",
    heure="ex. 9h, 20:30",
    texte="ex. @Membres réunion ! — \\n = retour à la ligne / line break",
    jour="25/12, 25/12/2027, demain, lundi… (vide = prochaine fois) / DD/MM, monday…",
    repetition="non, 3 jours, 2 semaines, 1 mois, 6h… / no, 3 days, 2 weeks…",
)
async def reminder_add(
    interaction: discord.Interaction,
    salon: discord.TextChannel,
    heure: str,
    texte: str,
    jour: str = "",
    repetition: str = "non",
) -> None:
    """Ajoute un rappel libre."""
    settings = settings_of(interaction)
    if len(settings.reminders) >= MAX_REMINDERS:
        await fail(interaction, f"{MAX_REMINDERS} rappels au maximum.", f"{MAX_REMINDERS} reminders at most.")
        return
    try:
        repeat = parse_repeat(repetition)
    except ValueError:
        await fail(
            interaction,
            f"Répétition invalide : `{repetition}`. Exemples : non, 1 jour, 2 semaines, 1 mois, 6h.",
            f"Invalid repeat: `{repetition}`. Examples: no, 1 day, 2 weeks, 1 month, 6h.",
        )
        return
    try:
        start = parse_start(jour, heure, datetime.datetime.now(zone(settings.timezone)))
    except (ValueError, OverflowError):
        await fail(
            interaction,
            f"Jour ou heure invalide, ou déjà passé : `{jour} {heure}`. Exemples : 25/12, demain, lundi ; 20h30.",
            f"Invalid or past day or time: `{jour} {heure}`. Examples: 25/12 (DD/MM), tomorrow, monday; 20:30.",
        )
        return
    text = command_text(interaction, texte)
    if not text:
        await fail(interaction, "Le message est vide.", "The message is empty.")
        return
    reminder = put_reminder(settings, salon.id, text, start, repeat)
    await done(
        interaction, settings, "reminders",
        f"Rappel prévu <t:{reminder.next_at}:F> dans {salon.mention}.",
        f"Reminder set for <t:{reminder.next_at}:F> in {salon.mention}.",
    )


@reminder_add.autocomplete("repetition")
async def repeat_autocomplete(_interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    """Fréquences courantes (toute autre est acceptée)."""
    current = current.lower()
    return [
        app_commands.Choice(name=label, value=value)
        for value, label in REPEAT_SUGGESTIONS if current in label.lower() or current in value
    ]


@reminder_group.command(name="retirer", description="Supprimer un rappel / Remove a reminder")
async def reminder_remove(interaction: discord.Interaction, rappel: int) -> None:
    """Retire un rappel libre."""
    settings = settings_of(interaction)
    kept = [r for r in settings.reminders if r.id != rappel]
    if len(kept) == len(settings.reminders):
        await fail(interaction, f"Aucun rappel `{rappel}`.", f"No reminder `{rappel}`.")
        return
    settings.reminders = kept
    await done(interaction, settings, "reminders", "Rappel supprimé.", "Reminder removed.")


@reminder_remove.autocomplete("rappel")
async def reminder_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[int]]:
    """Rappels prévus."""
    settings, lang = settings_of(interaction), ui_language(interaction)
    labels = []
    for r in settings.reminders:
        when = datetime.datetime.fromtimestamp(r.next_at, zone(settings.timezone))
        labels.append((f"{when:%d/%m %H:%M} ({repeat_text(r, lang)}) — {one_line(r.text, 60)}"[:100], r.id))
    return [app_commands.Choice(name=n, value=i) for n, i in labels if current.lower() in n.lower()][:25]


@reminder_group.command(name="liste", description="Rappels prévus / Scheduled reminders")
async def reminder_list(interaction: discord.Interaction) -> None:
    """Affiche les rappels libres."""
    assert interaction.guild is not None
    await ConfigPanel(interaction.guild, ui_language(interaction), "reminders").open(interaction)


# --- /nettoyage ---------------------------------------------------------------

purge_group = SettingsGroup(
    name="nettoyage", description="Salons vidés chaque jour / Channels emptied daily", parent=toadette,
)


@purge_group.command(name="ajouter", description="Vider ce salon chaque jour / Empty this channel daily")
async def purge_add(interaction: discord.Interaction, salon: discord.TextChannel) -> None:
    """Ajoute un salon au nettoyage."""
    settings = settings_of(interaction)
    if salon.id not in settings.purge.channel_ids:
        settings.purge.channel_ids.append(salon.id)
    await done(interaction, settings, "purge", f"{salon.mention} sera vidé.", f"{salon.mention} will be emptied.")


@purge_group.command(name="retirer", description="Ne plus vider ce salon / Stop emptying this channel")
async def purge_remove(interaction: discord.Interaction, salon: discord.TextChannel) -> None:
    """Retire un salon du nettoyage."""
    settings = settings_of(interaction)
    if salon.id not in settings.purge.channel_ids:
        await fail(interaction, f"{salon.mention} n'est pas nettoyé.", f"{salon.mention} isn't emptied.")
        return
    settings.purge.channel_ids.remove(salon.id)
    await done(interaction, settings, "purge", f"{salon.mention} ne sera plus vidé.", f"{salon.mention} won't be emptied.")


@purge_group.command(name="heure", description="Heure du nettoyage (off = désactiver) / Cleanup time")
@app_commands.describe(heure="ex. 23:30, ou off")
async def purge_time(interaction: discord.Interaction, heure: str) -> None:
    """Heure du nettoyage quotidien."""
    settings = settings_of(interaction)
    if is_off(heure):
        settings.purge.time = None
        await done(interaction, settings, "purge", "Nettoyage désactivé.", "Cleanup turned off.")
        return
    try:
        settings.purge.time = parse_time(heure)
    except ValueError:
        await fail(interaction, f"Heure invalide : `{heure}`.", f"Invalid time: `{heure}`.")
        return
    await done(interaction, settings, "purge", f"Nettoyage à {settings.purge.time}.", f"Cleanup at {settings.purge.time}.")


tree.add_command(toadette)
