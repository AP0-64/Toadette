"""Choix de la langue, saisies, migration, commandes et panneau dans toutes les langues."""
import datetime
import json
import logging
import re
import types
import unittest
from unittest import mock

import discord
from discord import app_commands

from bot import commands, forms, i18n, lobby, polls, settings, text, war
from bot.client import tree
from bot.i18n import LOCALES, resolve, t
from bot.panel import PAGES, ConfigPanel
from bot.reminders import UNITS, parse_repeat, parse_start, repeat_text
from bot.settings import CustomReminder, GuildSettings, Reminder, from_dict
from bot.state import LOBBY_TIME_PATTERN, Event, poll_event
from bot.timeutil import format_duration, parse_duration, parse_time

NOW = datetime.datetime(2026, 12, 29, 12, 0, tzinfo=datetime.timezone.utc)
settings.init_db()


def guild(guild_id: int = 1, locale: str = "en-US") -> types.SimpleNamespace:
    """Faux serveur."""
    return types.SimpleNamespace(id=guild_id, roles=[], get_channel=lambda _id: True, preferred_locale=locale)


def interaction(locale: str = "ja", manager: bool = True, where=None) -> mock.MagicMock:
    """Fausse interaction."""
    where = where or guild()
    fake = mock.MagicMock(locale=locale, guild=where, guild_id=where.id)
    fake.permissions.manage_guild = manager
    fake.response.send_message = mock.AsyncMock()
    fake.response.defer = mock.AsyncMock()
    fake.response.is_done = lambda: False
    fake.followup.send = mock.AsyncMock()
    return fake


def full_settings(guild_id: int, lang: str) -> GuildSettings:
    """Serveur où tout est activé."""
    s = GuildSettings(guild_id, language=lang)
    s.sq.channel_id = s.war.channel_id = s.lineup.channel_id = s.status.channel_id = s.updates.channel_id = 5
    s.war.drop_channel_id, s.purge.channel_ids = 5, [5, 6]
    s.sq.registration_url = "https://discord.com/channels/1/2"
    s.sq.pings = [Reminder(f"{h:02d}:00", "x" * 1900) for h in range(12)]
    s.reminders = [CustomReminder(i, 5, "x" * 1900, "2030-01-05T20:30", 1893871800 + i, 2, "week") for i in range(25)]
    return s


class ChoiceOfLanguage(unittest.TestCase):
    """Langue la plus proche, puis anglais."""

    def test_resolve(self) -> None:
        for code, expected in {
            "fr": "fr", "ja": "ja", "es-ES": "es-ES", "es-419": "es-ES", "en-GB": "en", "en-US": "en",
            "de": "en" if "de" not in LOCALES else "de", "": "en", None: "en",
        }.items():
            self.assertEqual(resolve(code), expected, code)
        self.assertEqual(resolve(discord.Locale.latin_american_spanish), "es-ES")

    def test_server_language(self) -> None:
        with mock.patch.object(text.client, "get_guild", return_value=guild(locale="ja")):
            self.assertEqual(text.guild_language(GuildSettings(1)), "ja")
            self.assertEqual(text.guild_language(GuildSettings(1, language="fr")), "fr")
        with mock.patch.object(text.client, "get_guild", return_value=None):
            self.assertEqual(text.guild_language(GuildSettings(1)), "en")

    def test_missing_key(self) -> None:
        with mock.patch.dict(LOCALES["ja"]), self.assertLogs("bot.i18n", logging.WARNING) as logs:
            i18n._warned.clear()  # pylint: disable=protected-access
            del LOCALES["ja"]["panel.off"]
            self.assertEqual(t("ja", "panel.off"), "Off")
            t("ja", "panel.off")
            self.assertEqual(t("ja", "does.not.exist"), "does.not.exist")
        self.assertEqual(len(logs.output), 2)

    def test_values_are_not_expanded(self) -> None:
        """Un nom de serveur ou une raison n'est jamais interprété."""
        self.assertIn("{cmd:config}", t("fr", "done.title", title="{cmd:config}"))

    def test_plurals(self) -> None:
        self.assertEqual(t("fr", "panel.home.purge", count=1, time="9"), "1 salon à 9")
        self.assertEqual(t("fr", "panel.home.purge", count=2, time="9"), "2 salons à 9")
        self.assertEqual(t("en", "repeat.week", count=1), "every week")
        self.assertEqual(t("ja", "repeat.week", count=2), "2週間ごと")


class Inputs(unittest.TestCase):
    """Le bot relit ce qu'il affiche, dans chaque langue."""

    def test_durations(self) -> None:
        for lang in LOCALES:
            for minutes in (0, 5, 45, 60, 65, 90, 1440, 6000):
                self.assertEqual(parse_duration(format_duration(minutes, lang), lang), minutes, lang)
        for typed, minutes in {"24h": 1440, "1h30": 90, "90m": 90, "90": 90, "1j": 1440, "1d": 1440}.items():
            self.assertEqual(parse_duration(typed), minutes)

    def test_repeats(self) -> None:
        for lang in LOCALES:
            for unit in UNITS:
                for every in (1, 2, 5, 12):
                    shown = repeat_text(CustomReminder(1, 1, "", "", 0, every, unit), lang)
                    self.assertEqual(parse_repeat(shown, lang), (every, unit), f"{lang} : {shown}")
            for key, expected in {"never": 0, "day": 1, "week": 1, "two_weeks": 2, "month": 1}.items():
                self.assertEqual(parse_repeat(t(lang, f"suggest.{key}.value"), lang)[0], expected, lang)
                self.assertEqual(parse_repeat(t(lang, f"suggest.{key}"), lang)[0], expected, lang)
            self.assertEqual(parse_repeat(t(lang, "form.reminder.repeat.placeholder"), lang)[0], 0)

    def test_dates(self) -> None:
        for lang in LOCALES:
            for date in (datetime.date(2027, 3, 4), datetime.date(2027, 12, 25)):
                shown = date.strftime(t(lang, "format.date_full"))
                self.assertEqual(parse_start(shown, "20:30", NOW, lang).date(), date, lang)
                shown = date.strftime(t(lang, "format.date_short"))
                self.assertEqual(parse_start(shown, "20:30", NOW, lang).date(), date, lang)
            for day in range(7):
                for word in LOCALES[lang][f"input.weekday.{day + 1}"]:
                    self.assertEqual(parse_start(word, "20:30", NOW, lang).weekday(), day, word)
            tomorrow = LOCALES[lang]["input.tomorrow"][0]
            self.assertEqual(parse_start(tomorrow, "9", NOW, lang).day, 30)

    def test_times(self) -> None:
        for typed in ("9h30", "09:30", "9H30", "9時30分", "９：３０"):
            self.assertEqual(parse_time(typed), "09:30")
        for typed in ("9", "9h", "9時"):
            self.assertEqual(parse_time(typed), "09:00")
        for typed in ("", "25", "9x", "abc", "9h3"):
            self.assertRaises(ValueError, parse_time, typed)

    def test_off(self) -> None:
        for word in ("off", "OFF", "non", "none", "no", "オフ", "désactivé"):
            self.assertTrue(commands.is_off(word), word)
        self.assertFalse(commands.is_off("21h"))


class Migration(unittest.TestCase):
    """Réglages d'avant la langue unique."""

    def test_language(self) -> None:
        on, off = {"channel_id": 1}, {"channel_id": None}
        for war_s, sq, expected in (
            ({**on, "language": "en"}, {**on, "language": "fr"}, "en"),
            ({**off, "language": "fr"}, {**on, "language": "en"}, "en"),
            ({**on, "language": "fr_en"}, {**off, "language": "en"}, "fr"),
            ({}, {}, "fr"),
        ):
            self.assertEqual(from_dict({"guild_id": 1, "war": war_s, "sq": sq}).language, expected)

    def test_default_texts(self) -> None:
        old = {
            "guild_id": 1,
            "war": {"reminders": [{"time": "09:00", "text": "Oubliez pas de voter"}, {"time": "10:00", "text": "Perso"}]},
            "status": {"online_text": "✅ Toadette est en ligne.", "offline_text": "Perso"},
        }
        s = from_dict(old)
        self.assertEqual([(r.preset, r.text) for r in s.war.reminders], [("vote", ""), ("", "Perso")])
        self.assertEqual(text.status_text(s, True), "✅ Toadette est en ligne.")
        self.assertEqual(text.status_text(s, False), "Perso")
        s.language = "ja"
        self.assertEqual(text.reminder_text(s, s.war.reminders[0]), t("ja", "default.reminder.vote"))
        self.assertEqual(text.reminder_text(s, s.war.reminders[1]), "Perso")

    def test_saved_then_read(self) -> None:
        for language in (None, "ja"):
            s = GuildSettings(77, language=language)
            settings.save_settings(s)
            row = settings.database().execute("SELECT data FROM guilds WHERE guild_id = 77").fetchone()
            self.assertEqual(from_dict(json.loads(row[0])), s)


class SlashCommands(unittest.IsolatedAsyncioTestCase):
    """Commandes envoyées à Discord."""

    async def test_payload(self) -> None:
        payload = await commands.toadette.get_translated_payload(tree, i18n.CommandTranslator())
        codes = [None, *(locale.value for locale in discord.Locale)]

        def longest(item: dict, field: str) -> int:
            values = [item.get(field, ""), *(item.get(f"{field}_localizations") or {}).values()]
            return max(len(str(v)) for v in values)

        def check(item: dict) -> int:
            size = longest(item, "name") + longest(item, "description")
            self.assertLessEqual(longest(item, "description"), 100, item["name"])
            children = item.get("options") or []
            self.assertLessEqual(len(children), 25)
            for code in codes:
                names = [(c.get("name_localizations") or {}).get(code, c["name"]) for c in children]
                self.assertEqual(len(names), len(set(names)), f"{code} : noms en double dans {item['name']}")
                for name in names:
                    self.assertRegex(name, r"^[-_\w]{1,32}$")
                    self.assertEqual(name, name.lower())
            for choice in item.get("choices") or []:
                self.assertLessEqual(longest(choice, "name"), 100)
                size += longest(choice, "name") + len(str(choice["value"]))
            return size + sum(check(child) for child in children)

        # Discord ne compte que la plus longue traduction de chaque champ
        self.assertLessEqual(check(payload), 8000)
        names = {c["name"]: c["name_localizations"] for c in payload["options"]}
        self.assertEqual(names["language"]["fr"], "langue")
        self.assertEqual(names["language"]["es-419"], "idioma")
        self.assertNotIn("de", names["language"] if "de" not in LOCALES else {})

    async def test_text_shows_real_names(self) -> None:
        self.assertEqual(t("fr", "update.footer"), "Détails : `/toadette help`")
        self.assertIn("/toadette 交流戦 チャンネル", t("ja", "help.war.commands"))

    async def test_language_needs_permission(self) -> None:
        with self.assertRaises(commands.Refused) as refused:
            await commands.language_command.callback(interaction(manager=False), "fr")
        self.assertEqual(refused.exception.key, "error.permission")

    async def test_language_is_saved(self) -> None:
        for typed, expected in (("ja", "ja"), ("Español", "es-ES"), ("auto", None)):
            fake = interaction("fr", where=guild(88))
            await commands.language_command.callback(fake, typed)
            row = settings.database().execute("SELECT data FROM guilds WHERE guild_id = 88").fetchone()
            self.assertEqual(json.loads(row[0])["language"], expected)
            self.assertTrue(fake.response.send_message.call_args.kwargs["ephemeral"])
        with self.assertRaises(commands.Refused):
            await commands.language_command.callback(interaction(), "klingon")

    async def test_autocomplete(self) -> None:
        find = commands.language_autocomplete
        found = await find(interaction("fr"), "japon")
        self.assertEqual([(c.name, c.value) for c in found], [("日本語", "ja")])
        everything = await find(interaction("ja"), "")
        self.assertEqual(everything[0].value, "auto")
        many = {f"x{i}": LOCALES["en"] for i in range(40)}
        with mock.patch.dict(LOCALES, many):
            self.assertEqual(len(await find(interaction("fr"), "")), 25)

    async def test_error_in_user_language(self) -> None:
        fake = interaction("es-419")
        await commands.on_command_error(fake, commands.Refused("error.empty"))
        self.assertEqual(fake.response.send_message.call_args.args[0], "⚠️ El mensaje está vacío.")
        await commands.on_command_error(fake, app_commands.AppCommandError("x"))
        self.assertEqual(fake.response.send_message.call_args.args[0], f"⚠️ {t('es-ES', 'error.unknown')}")


class Panel(unittest.IsolatedAsyncioTestCase):
    """Chaque page et chaque formulaire, dans chaque langue."""

    def setUp(self) -> None:
        i18n._warned.clear()  # pylint: disable=protected-access

    def tearDown(self) -> None:
        self.assertEqual(i18n._warned, set(), "avertissements de traduction")  # pylint: disable=protected-access

    def check(self, panel: ConfigPanel) -> None:
        """Limites de Discord : 40 composants, 4000 caractères."""
        content = 0
        for item in panel.walk_children():
            if isinstance(item, discord.ui.TextDisplay):
                content += len(item.content)
                self.assertIsNone(re.search(r"\{(?!sub|heure|manquants)", item.content), item.content)
        self.assertLessEqual(content, 4000)
        self.assertLessEqual(panel.total_children_count, 40)

    async def test_pages_and_forms(self) -> None:
        for lang in LOCALES:
            for number, server in enumerate((GuildSettings(1, language=lang), full_settings(1, lang))):
                with mock.patch.dict(settings._cache, {1: server}):  # pylint: disable=protected-access
                    for page in PAGES:
                        with self.subTest(lang=lang, page=page, full=number):
                            self.check(ConfigPanel(guild(), lang, page))
                    panel = ConfigPanel(guild(), lang, "war_drops")
                    for form in forms.PanelModal.__subclasses__():
                        with self.subTest(lang=lang, form=form.__name__):
                            form(panel).to_dict()

    async def test_many_languages(self) -> None:
        with mock.patch.dict(LOCALES, {f"x{i}": LOCALES["en"] for i in range(40)}):
            for page in (0, 1):
                panel = ConfigPanel(guild(), "fr", "language")
                panel.list_page = page
                panel.build()
                self.check(panel)

    async def test_unchanged_default_follows_language(self) -> None:
        """Valider un formulaire sans toucher au message par défaut ne le fige pas dans une langue."""
        server = GuildSettings(1, language="ja")
        with mock.patch.dict(settings._cache, {1: server}):  # pylint: disable=protected-access
            panel = ConfigPanel(guild(), "fr", "status")
            for form in (forms.StatusModal(panel), forms.LineupModal(panel)):
                for item in form.walk_children():
                    if isinstance(item, discord.ui.TextInput):
                        item._value = item.default  # pylint: disable=protected-access
                form.apply()
        self.assertIsNone(server.status.online_text)
        self.assertIsNone(server.lineup.text)
        self.assertEqual(server.lineup.check_before, 9)


class PublicMessages(unittest.IsolatedAsyncioTestCase):
    """Messages publics : langue du serveur. Les repères relus par le bot ne changent pas."""

    async def test_poll(self) -> None:
        event = Event("12", "3v3", 2_000_000_000)
        for lang in LOCALES:
            server = GuildSettings(1, language=lang)
            embed = discord.Embed(
                title="3v3 (ID: #12)", description=polls.build_description(event.timestamp, server.sq, lang), color=1,
            )
            message = mock.MagicMock(embeds=[embed], author=polls.client.user, components=[])
            self.assertEqual(poll_event(message), event)
            poll = polls.read_poll(message, server)
            assert poll is not None
            self.assertEqual(poll.language, lang)
            view = polls.poll_view(server.sq, lang)
            message.components = [mock.MagicMock(
                spec=discord.ActionRow, children=[
                    mock.MagicMock(spec=discord.Button, custom_id=b.custom_id, label=b.label, style=b.style)
                    for b in view.children
                ],
            )]
            self.assertFalse(polls.poll_outdated(message, poll))
            poll.language = "ja" if lang != "ja" else "fr"
            self.assertTrue(polls.poll_outdated(message, poll))

    async def test_lobby(self) -> None:
        server = full_settings(1, "fr")
        for lang in LOCALES:
            for name in ("3v3", "FFA"):
                content = lobby.lobby_text(Event("12", name, 2_000_000_000), list(range(10**18, 10**18 + 12)), server.sq, lang)
                found = LOBBY_TIME_PATTERN.search(content)
                assert found
                self.assertEqual(found.group(1), "2000000000")
                self.assertLessEqual(len(content), 2000)

    async def test_missing_line(self) -> None:
        for lang in LOCALES:
            self.assertEqual(t(lang, "war.missing_line", time="<t:1:t>", missing=2), "<t:1:t> : +2")
        self.assertEqual(war.poll_title(GuildSettings(1, language="ja"), 2_000_000_000)[:3], "War")

    async def test_copy_is_private(self) -> None:
        """Réponse privée du bouton Copier : langue de la personne, pas du serveur."""
        server = GuildSettings(1, language="fr")
        embed = discord.Embed(title="War 21", description="<t:2000000000:F>")
        fake = interaction("ja")
        fake.message = mock.MagicMock(id=5, embeds=[embed], author=polls.client.user)
        with mock.patch.dict(settings._cache, {1: server}):  # pylint: disable=protected-access
            await polls.send_names(fake)
        self.assertEqual(fake.response.send_message.call_args.args[0], t("ja", "poll.no_answer"))


if __name__ == "__main__":
    unittest.main()
