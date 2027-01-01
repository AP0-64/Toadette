"""/serveurs : réservée au propriétaire, sur son seul serveur, avec une réponse privée."""
import datetime
import unittest
from types import SimpleNamespace
from unittest import mock

import discord

from bot import owner, status
from bot.client import tree
from bot.commands import Refused


def http_error() -> discord.HTTPException:
    return discord.HTTPException(mock.MagicMock(status=500, reason="x"), "x")


class OwnerCommand(unittest.IsolatedAsyncioTestCase):
    async def test_only_owner(self) -> None:
        for owner_id, user_id, allowed in ((1, 1, True), (1, 2, False), (None, 2, False)):
            fake = mock.MagicMock(user=SimpleNamespace(id=user_id))
            with mock.patch.object(owner, "fetch_owner_id", mock.AsyncMock(return_value=owner_id)):
                if allowed:
                    self.assertTrue(await owner.servers_command._check_can_run(fake))
                else:
                    with self.assertRaises(Refused):
                        await owner.servers_command._check_can_run(fake)

    async def test_unknown_owner(self) -> None:
        """Discord ne répond pas : personne n'est propriétaire."""
        with mock.patch.object(status, "client", mock.MagicMock(application_info=mock.AsyncMock(side_effect=http_error()))):
            self.assertIsNone(await status.fetch_owner_id())

    async def test_registered_on_one_guild_only(self) -> None:
        home = discord.Object(id=77)
        with mock.patch.object(tree, "sync", mock.AsyncMock()) as sync:
            with mock.patch.object(owner, "text_channel", mock.AsyncMock(return_value=None)):
                await owner.register_owner_commands()
            sync.assert_not_awaited()
            with mock.patch.object(owner, "text_channel", mock.AsyncMock(return_value=SimpleNamespace(guild=home))):
                await owner.register_owner_commands()
            sync.assert_awaited_once_with(guild=home)
        self.addCleanup(tree.clear_commands, guild=home)
        self.assertIn(owner.servers_command, tree.get_commands(guild=home))
        self.assertNotIn(owner.servers_command, tree.get_commands())

    async def test_private_answer(self) -> None:
        joined = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        guilds = [
            SimpleNamespace(name=f"Serveur *{i}* " + "x" * 80, member_count=i, me=SimpleNamespace(joined_at=joined))
            for i in range(100)
        ]
        fake = mock.MagicMock(locale="fr")
        fake.response.defer, fake.followup.send = mock.AsyncMock(), mock.AsyncMock()
        with mock.patch.object(owner, "client", SimpleNamespace(guilds=guilds)):
            await owner.servers_command.callback(fake)
        fake.response.defer.assert_awaited_once_with(ephemeral=True)
        sent = [call.kwargs for call in fake.followup.send.await_args_list]
        self.assertTrue(all(kwargs["ephemeral"] for kwargs in sent))
        self.assertTrue(all(len(kwargs["embed"].description) <= 4096 for kwargs in sent))
        self.assertEqual(sum(kwargs["embed"].description.count("\n") for kwargs in sent), 100)


if __name__ == "__main__":
    unittest.main()
