"""Sondages : ce qui est affiché est bien relu, et chaque catégorie a son bouton Copier."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.components import _component_factory

from bot import polls, state
from bot.config import CAN_EMOJI, WAR_COLOR
from bot.settings import GuildSettings

BOT = object()
STAMP = 1_800_000_000


def posted(view=None, embeds=()) -> SimpleNamespace:
    """Message du bot tel que Discord le renvoie."""
    components = [_component_factory(c) for c in view.to_components()] if view else []
    return SimpleNamespace(id=1, author=BOT, embeds=list(embeds), components=components, edit=AsyncMock())


class PollMessages(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.settings = GuildSettings(guild_id=1)
        self.votes = polls.empty_votes()
        patcher = patch.object(state, "client", SimpleNamespace(user=BOT))
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in (("guild_language", "fr"), ("get_votes", self.votes), ("ui_language", "fr"),
                            ("get_settings", self.settings)):
            patcher = patch.object(polls, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def view(self, title: str = "War 21") -> polls.PollView:
        return polls.PollView(self.settings.war, title, STAMP, WAR_COLOR, "fr", self.votes)

    def copy_ids(self) -> list[str]:
        return [b.custom_id for b in self.view().walk_children() if isinstance(b, polls.CopyButton)]

    async def test_read_back(self) -> None:
        war, sq = posted(self.view()), posted(self.view("3v3 (ID: #12)"))
        self.assertEqual(polls.war_timestamp(war), STAMP)
        self.assertIsNone(state.poll_event(war))
        self.assertEqual(state.poll_event(sq), state.Event("12", "3v3", STAMP))
        self.assertIsNone(polls.war_timestamp(sq))

    async def test_copy_buttons(self) -> None:
        self.assertEqual(self.copy_ids(), ["war:copy_names"])
        self.votes[CAN_EMOJI][5] = "Paolo"
        self.votes["❌"][6] = "Luigi"
        self.assertEqual(self.copy_ids(), ["war:copy:can", "war:copy:cant", "war:copy_names"])
        self.settings.war.copy_button = False
        self.assertEqual(self.copy_ids(), [])

    async def test_refresh_only_if_changed(self) -> None:
        self.votes[CAN_EMOJI][5] = "Paolo"
        message = posted(self.view())
        await polls.refresh_buttons(message, self.settings)
        message.edit.assert_not_awaited()
        self.settings.war.copy_button = False
        await polls.refresh_buttons(message, self.settings)
        message.edit.assert_awaited_once()

    async def test_buttons_move_under_the_box(self) -> None:
        """Un sondage posté avec les boutons dans le cadre est remis à jour."""
        view = self.view()
        box, buttons = view.children
        self.assertIsInstance(buttons, discord.ui.ActionRow)
        view.remove_item(buttons)
        box.add_item(buttons)
        message = posted(view)
        await polls.refresh_buttons(message, self.settings)
        message.edit.assert_awaited_once()

    async def test_old_embed_is_converted(self) -> None:
        message = posted(embeds=[discord.Embed(title="War 21", description=f"<t:{STAMP}:F> - <t:{STAMP}:R>")])
        await polls.refresh_buttons(message, self.settings)
        self.assertIsNone(message.edit.await_args.kwargs["embed"])
        self.assertEqual(polls.war_timestamp(posted(message.edit.await_args.kwargs["view"])), STAMP)

    async def test_copied_names(self) -> None:
        self.votes[CAN_EMOJI].update({5: "Paolo", 7: "Mario"})
        self.votes["❌"][6] = "Luigi"
        for category, expected in ((CAN_EMOJI, "Paolo, Mario"), (None, "Paolo, Mario, Luigi")):
            send = AsyncMock()
            interaction = SimpleNamespace(
                message=posted(self.view()), guild_id=1, response=SimpleNamespace(send_message=send)
            )
            await polls.send_names(interaction, category)
            send.assert_awaited_once()
            self.assertEqual(send.await_args.args[0], expected)

    async def test_every_button_is_persistent(self) -> None:
        for emoji in self.votes:
            self.votes[emoji][5] = "Paolo"
        known = {b.custom_id for b in polls.PollButtons().children}
        shown = {b.custom_id for b in self.view().walk_children() if isinstance(b, discord.ui.Button)}
        self.assertEqual(shown, known)
        self.assertTrue(self.view().is_persistent())


if __name__ == "__main__":
    unittest.main()
