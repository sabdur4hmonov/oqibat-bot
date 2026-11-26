import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage

from bot.db.models import Chat, User
from bot.services.sender import Sender

METHOD = SendMessage(chat_id=1, text="test")


async def test_rate_limit_retries_exactly_once(sessions, fake_clock):
    operation = AsyncMock(
        side_effect=[TelegramRetryAfter(method=METHOD, message="wait", retry_after=2), "sent"]
    )
    assert await Sender(sessions, clock=fake_clock).send(1, operation) == "sent"
    assert fake_clock.now() >= 2
    assert operation.await_count == 2


async def test_second_rate_limit_does_not_escape(sessions, fake_clock):
    operation = AsyncMock(
        side_effect=TelegramRetryAfter(method=METHOD, message="wait", retry_after=1)
    )
    assert await Sender(sessions, clock=fake_clock).send(1, operation) is None
    assert operation.await_count == 2


@pytest.mark.parametrize("chat_id", [1, -1])
async def test_forbidden_marks_target_inactive(sessions, chat_id):
    async with sessions.begin() as session:
        session.add(User(id=1, first_name="Test", started_private=True))
        session.add(Chat(id=-1, title="Sinov"))
    operation = AsyncMock(side_effect=TelegramForbiddenError(method=METHOD, message="forbidden"))
    assert await Sender(sessions).send(chat_id, operation) is None
    async with sessions() as session:
        user = await session.get(User, 1)
        chat = await session.get(Chat, -1)
        assert user.started_private == (chat_id != 1)
        assert chat.is_active == (chat_id != -1)


async def test_forbidden_after_retry_marks_inactive(sessions, fake_clock):
    async with sessions.begin() as session:
        session.add(User(id=1, first_name="Test", started_private=True))
    operation = AsyncMock(
        side_effect=[
            TelegramRetryAfter(method=METHOD, message="wait", retry_after=1),
            TelegramForbiddenError(method=METHOD, message="blocked"),
        ]
    )
    assert await Sender(sessions, clock=fake_clock).send(1, operation) is None
    async with sessions() as session:
        assert (await session.get(User, 1)).started_private is False


async def test_database_failure_during_forbidden_is_contained(sessions):
    operation = AsyncMock(side_effect=TelegramForbiddenError(method=METHOD, message="blocked"))
    with patch("bot.services.sender.mark_inactive", side_effect=RuntimeError("database offline")):
        assert await Sender(sessions).send(1, operation) is None


async def test_other_errors_do_not_crash_next_send(sessions):
    sender = Sender(sessions)
    operation = AsyncMock(side_effect=TelegramBadRequest(method=METHOD, message="bad request"))
    assert await sender.send(1, operation) is None
    assert await sender.send(1, AsyncMock(return_value="next")) == "next"
    assert operation.await_count == 1


async def test_cancellation_propagates(sessions):
    with pytest.raises(asyncio.CancelledError):
        await Sender(sessions).send(1, AsyncMock(side_effect=asyncio.CancelledError))


async def test_slow_background_sends_never_take_every_slot_from_games(sessions):
    from bot.services.sender import MAX_ACTIVE, MAX_LOW_PRIORITY_ACTIVE, Priority

    sender = Sender(sessions)
    release = asyncio.Event()
    started = []

    async def slow_bulk():
        started.append("bulk")
        await release.wait()
        return "bulk"

    async def game():
        started.append("game")
        return "game"

    bulk = [
        asyncio.create_task(sender.send(-100 - i, slow_bulk, priority=Priority.ANNOUNCEMENT))
        for i in range(MAX_ACTIVE + 5)
    ]
    for _ in range(50):
        await asyncio.sleep(0)
    assert started.count("bulk") == MAX_LOW_PRIORITY_ACTIVE
    assert await asyncio.wait_for(sender.send(-1, game, priority=Priority.GAME), 1) == "game"
    release.set()
    assert await asyncio.gather(*bulk) == ["bulk"] * (MAX_ACTIVE + 5)
    assert started.count("bulk") == MAX_ACTIVE + 5
    await sender.close()
