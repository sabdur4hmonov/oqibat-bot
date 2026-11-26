import asyncio
from datetime import timedelta
from unittest.mock import patch

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from test_easy_games import game_app as game_app
from test_group_flows import callback
from test_private_games import dm_update

from bot import texts
from bot.db.models import Chat
from bot.services.announcements import BATCH_SIZE, Announcements, announcement_body
from bot.services.sender import Priority
from bot.utils.time import utc_now


def choice(data, user_id, *, message_id=100, private=True):
    update = callback(data, user_id)
    if private:
        query = update.callback_query
        message = query.message
        chat = message.chat.model_copy(update={"id": 123, "type": "private"})
        message = message.model_copy(update={"chat": chat, "message_id": message_id})
        update = update.model_copy(
            update={"callback_query": query.model_copy(update={"message": message})}
        )
    return update


def test_announcement_text_budget_and_html_escape():
    assert announcement_body("  <b>&</b>  ") == "&lt;b&gt;&amp;&lt;/b&gt;"
    assert announcement_body("😀" * 1500)
    assert announcement_body("😀" * 1501) is None
    assert announcement_body("   ") is None


async def test_preview_cancel_foreign_stale_and_owner_only(game_app):
    feed, transport, runtime = game_app
    await feed(dm_update("/elon Matn", 1))
    assert transport.methods[-1].text == texts.OWNER_ONLY
    await feed(dm_update("/elon", 123))
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_USAGE
    await feed(dm_update("/elon <b>Salom</b>", 123))
    preview = transport.methods[-1]
    assert "&lt;b&gt;Salom&lt;/b&gt;" in preview.text
    send, cancel = [button.callback_data for button in preview.reply_markup.inline_keyboard[0]]
    for update in (
        choice(send, 1),
        choice(send, 123, private=False),
        choice(send, 123, message_id=101),
    ):
        await feed(update)
        assert isinstance(transport.methods[-1], AnswerCallbackQuery)
        assert transport.methods[-1].show_alert
    await feed(choice(cancel, 123))
    assert isinstance(transport.methods[-1], EditMessageText)
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_CANCELLED
    await feed(choice(send, 123))
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_EXPIRED
    assert not runtime.announcements.running
    await feed(dm_update("/elon Yangisi", 123))
    draft = runtime.announcements.draft
    runtime.announcements.clock = lambda: draft.expires_at
    await feed(choice(f"elon:s:{draft.token}", 123))
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_EXPIRED


async def test_confirm_batches_priority_forbidden_skipped_and_persistent_limit(
    game_app, sessions, fake_clock
):
    feed, transport, runtime = game_app
    service = runtime.announcements
    async with sessions.begin() as session:
        session.add_all(Chat(id=-idx, title="Sinov") for idx in range(2, BATCH_SIZE + 4))
        session.add(Chat(id=-5000, title="Nofaol sinov", is_active=False))
    await feed(dm_update("/elon <i>Xabar</i>", 123))
    confirm = transport.methods[-1].reply_markup.inline_keyboard[0][0].callback_data
    original_request, original_send = transport.make_request, runtime.sender.send
    original_deliver = service.deliver
    group_attempts, priorities = [], []

    async def request(bot, method, timeout=None):  # noqa: ASYNC109 - aiogram interface
        if isinstance(method, SendMessage) and method.chat_id < 0:
            group_attempts.append((method.chat_id, fake_clock.now(), method.text))
            if method.chat_id == -3:
                raise TelegramForbiddenError(method=method, message="kicked")
        return await original_request(bot, method, timeout)

    async def queue(chat_id, operation, **kwargs):
        if chat_id < 0:
            priorities.append(kwargs["priority"])
        return await original_send(chat_id, operation, **kwargs)

    async def deliver(chat_id, body):
        if chat_id == -2:
            async with sessions.begin() as session:
                (await session.get(Chat, -2)).is_active = False
        return await original_deliver(chat_id, body)

    with (
        patch.object(transport, "make_request", side_effect=request),
        patch.object(runtime.sender, "send", side_effect=queue),
        patch.object(service, "deliver", side_effect=deliver),
    ):
        await asyncio.gather(feed(choice(confirm, 123)), feed(choice(confirm, 123)))
        await runtime.effects.drain()
    assert priorities == [Priority.ANNOUNCEMENT] * (BATCH_SIZE + 2)
    assert all(Priority.ANNOUNCEMENT > value for value in (Priority.BULK, Priority.GAME))
    assert len(group_attempts) == len({target for target, _, _ in group_attempts}) == BATCH_SIZE + 2
    assert (
        max(when for _, when, _ in group_attempts) - min(when for _, when, _ in group_attempts) >= 1
    )
    assert all(body == "&lt;i&gt;Xabar&lt;/i&gt;" for _, _, body in group_attempts)
    assert any(
        isinstance(m, SendMessage)
        and m.chat_id == 123
        and m.text == texts.ANNOUNCEMENT_REPORT.format(sent=BATCH_SIZE + 1, failed=1, skipped=1)
        for m in transport.methods
    )
    async with sessions() as session:
        assert not (await session.get(Chat, -3)).is_active

    persisted_at = utc_now()
    service.clock = lambda: persisted_at + timedelta(hours=23)
    restarted = Announcements(
        sessions, service.bot, service.sender, service.effects, 123, clock=service.clock
    )
    assert not await restarted.start("too soon")
    restarted.clock = lambda: persisted_at + timedelta(hours=24)
    another = Announcements(
        sessions, service.bot, service.sender, service.effects, 123, clock=restarted.clock
    )
    results = await asyncio.gather(restarted.start("next day"), another.start("same time"))
    assert sorted(results) == [False, True]
    await runtime.effects.drain()
