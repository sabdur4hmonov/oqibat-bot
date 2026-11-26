from html import escape
from unittest.mock import patch

from aiogram.methods import GetChatMember, SendMessage
from aiogram.types import ChatMemberLeft
from test_challenge_flows import command_update
from test_easy_games import game_app as game_app
from test_group_flows import tg_user
from test_mafia_flows import start_link

from bot import texts
from bot.db.models import Membership
from bot.services.auto_join import command_name


def notices(transport, name):
    text = texts.AUTO_JOINED.format(name=name)
    return [m for m in transport.methods if isinstance(m, SendMessage) and m.text == text]


def test_command_name_parsing():
    assert command_name("/viktorina") == "viktorina"
    assert command_name("/Mafia@DavrakashUzBot extra") == "mafia"
    assert command_name("salom") is None and command_name(None) is None


async def test_new_player_is_joined_by_starting_a_game_once(game_app, sessions):
    feed, transport, runtime = game_app
    assert not runtime.participants.contains(-1, 77)
    await feed(command_update("/viktorina", user_id=77))
    await runtime.effects.drain()
    assert runtime.participants.contains(-1, 77)
    assert runtime.game_cache.main(-1) is not None  # the game started, no "join first"
    assert not any(
        isinstance(m, SendMessage) and m.text == texts.GAME_JOIN_FIRST for m in transport.methods
    )
    assert len(notices(transport, escape(tg_user(77).first_name))) == 1
    # Ordinary chatter and non-game commands never enroll anyone.
    await feed(command_update("/top", message_id=111, user_id=78))
    await runtime.effects.drain()
    assert not runtime.participants.contains(-1, 78)


async def test_explicit_opt_out_is_respected_and_rejoin_still_works(game_app, sessions):
    feed, transport, runtime = game_app
    await feed(command_update("/chiqish", user_id=2))
    assert not runtime.participants.contains(-1, 2)
    async with sessions() as session:
        assert (await session.get(Membership, (-1, 2))).opted_out_at is not None
    await feed(command_update("/viktorina", message_id=112, user_id=2))
    await runtime.effects.drain()
    assert not runtime.participants.contains(-1, 2)
    assert transport.methods[-1].text == texts.GAME_JOIN_FIRST
    await feed(command_update("/qoshilish", message_id=113, user_id=2))
    async with sessions() as session:
        assert (await session.get(Membership, (-1, 2))).opted_out_at is None
    assert runtime.participants.contains(-1, 2)


async def test_private_game_link_joins_only_real_group_members(game_app, sessions):
    feed, transport, runtime = game_app
    await feed(command_update("/mafia"))
    game = runtime.game_cache.main(-1)
    await feed(start_link(game.id, 77))
    await runtime.effects.drain()
    assert runtime.participants.contains(-1, 77)
    assert str(77) in runtime.game_cache.get(game.id).state["players"]

    original = transport.make_request

    async def request(bot, method, timeout=None):  # noqa: ASYNC109 - aiogram interface
        if isinstance(method, GetChatMember) and method.user_id == 88:
            transport.methods.append(method)
            return ChatMemberLeft(user=tg_user(88))
        return await original(bot, method, timeout)

    with patch.object(transport, "make_request", side_effect=request):
        await feed(start_link(game.id, 88))
    assert not runtime.participants.contains(-1, 88)
    assert transport.methods[-1].text == texts.MAFIA_OPT_IN
