import asyncio
from datetime import time, timedelta
from unittest.mock import patch

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import AnswerCallbackQuery, CopyMessage, EditMessageText, SendMessage
from aiogram.types import MessageId
from test_easy_games import game_app as game_app
from test_group_flows import callback
from test_private_games import dm_update

from bot import texts
from bot.db.models import AdDelivery, Chat
from bot.services.announcements import (
    BATCH_SIZE,
    Announcements,
    announcement_body,
    parse_button,
    parse_command,
)
from bot.services.game_cache import GameView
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


def reply_update(text, user, source_from):
    """Owner replies with /elon to a message that `source_from` sent in the private chat."""
    update = dm_update(text, user)
    source = {
        "message_id": 77,
        "date": update.message.date,
        "chat": {"id": user, "type": "private"},
        "from": {"id": source_from, "is_bot": source_from == 123456789, "first_name": "S"},
        "photo": [{"file_id": "f", "file_unique_id": "u", "width": 10, "height": 10}],
        "caption": "<b>Reklama</b>",
    }
    return update.__class__.model_validate(
        {
            **update.model_dump(),
            "message": {**update.message.model_dump(), "reply_to_message": source},
        }
    )


def test_announcement_text_budget_and_html_escape():
    assert announcement_body("  <b>&</b>  ") == "&lt;b&gt;&amp;&lt;/b&gt;"
    assert announcement_body("😀" * 1500)
    assert announcement_body("😀" * 1501) is None
    assert announcement_body("   ") is None


def test_button_and_command_parsing():
    assert parse_button("Kanalga o’tish | https://t.me/oqibat") == (
        "Kanalga o’tish",
        "https://t.me/oqibat",
    )
    assert parse_button("Ochish|tg://resolve?domain=oqibat") == (
        "Ochish",
        "tg://resolve?domain=oqibat",
    )
    for bad in ("Tugma | javascript:alert(1)", "Tugma | ftp://x", "| https://x.uz", "Tugma"):
        assert parse_button(bad) is None
    assert parse_button("A" * 41 + " | https://x.uz") is None
    body, button, ok = parse_command("Salom <b>do‘stlar</b>\nSaytga | https://oqibat.com")
    assert ok and body == "Salom &lt;b&gt;do‘stlar&lt;/b&gt;"
    assert button == ("Saytga", "https://oqibat.com")
    assert parse_command("Matn\nSaytga | http//xato") == (None, None, False)
    assert parse_command("Narxi 10 | 20 ming") == ("Narxi 10 | 20 ming", None, True)
    assert parse_command("") == (None, None, True)


async def test_preview_cancel_foreign_stale_and_owner_only(game_app):
    feed, transport, runtime = game_app
    await feed(dm_update("/elon Matn", 1))
    assert transport.methods[-1].text == texts.OWNER_ONLY
    await feed(dm_update("/elon", 123))
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_USAGE
    await feed(dm_update("/elon <b>Salom</b>\nSayt | https://oqibat.com", 123))
    shown, control = transport.methods[-2:]
    assert isinstance(shown, SendMessage) and shown.text == "&lt;b&gt;Salom&lt;/b&gt;"
    assert shown.reply_markup.inline_keyboard[0][0].url == "https://oqibat.com"
    assert control.text == texts.ANNOUNCEMENT_CONFIRM.format(count=1, cap=3)
    send, cancel = [button.callback_data for button in control.reply_markup.inline_keyboard[0]]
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
    await feed(dm_update("/elon Matn\nSayt | http//xato", 123))
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_BAD_BUTTON
    await feed(dm_update("/elon Yangisi", 123))
    draft = runtime.announcements.draft
    runtime.announcements.clock = lambda: draft.expires_at
    await feed(choice(f"elon:s:{draft.token}", 123))
    assert transport.methods[-1].text == texts.ANNOUNCEMENT_EXPIRED


async def test_reply_to_any_owner_message_is_copied_with_button(game_app, sessions):
    feed, transport, runtime = game_app
    service = runtime.announcements
    async with sessions.begin() as session:
        chat = await session.get(Chat, -1)
        chat.quiet_start = chat.quiet_end = time(0)  # no quiet hours, whatever the clock says
    copies = []
    original = transport.make_request

    async def request(bot, method, timeout=None):  # noqa: ASYNC109 - aiogram interface
        if isinstance(method, CopyMessage):
            copies.append(method)
            return MessageId(message_id=500 + len(copies))
        return await original(bot, method, timeout)

    with patch.object(transport, "make_request", side_effect=request):
        await feed(reply_update("/elon", 123, 123456789))
        assert transport.methods[-1].text == texts.ANNOUNCEMENT_BAD_SOURCE
        await feed(reply_update("/elon xato tugma", 123, 123))
        assert transport.methods[-1].text == texts.ANNOUNCEMENT_BAD_BUTTON
        await feed(reply_update("/elon Batafsil | https://oqibat.com", 123, 123))
        preview = copies[-1]
        assert (preview.chat_id, preview.from_chat_id, preview.message_id) == (123, 123, 77)
        assert preview.reply_markup.inline_keyboard[0][0].text == "Batafsil"
        confirm = transport.methods[-1].reply_markup.inline_keyboard[0][0].callback_data
        await feed(choice(confirm, 123))
        await runtime.effects.drain()
    group_copy = copies[-1]
    assert (group_copy.chat_id, group_copy.from_chat_id, group_copy.message_id) == (-1, 123, 77)
    assert group_copy.reply_markup.inline_keyboard[0][0].url == "https://oqibat.com"
    assert not service.running
    report = texts.announcement_report({"sent": 1})
    assert any(isinstance(m, SendMessage) and m.text == report for m in transport.methods)
    async with sessions() as session:
        assert (await session.get(AdDelivery, 1)).chat_id == -1


async def test_quiet_daily_cap_busy_game_defer_and_report(game_app, sessions):
    feed, transport, runtime = game_app
    service = runtime.announcements
    service.defer_interval, service.defer_rounds = 0, 3
    now = utc_now()
    async with sessions.begin() as session:
        session.add_all(
            [
                # -11: always quiet; -12: capped; -13: busy then free; -14: busy forever
                Chat(id=-11, title="Tun", quiet_start=time(0), quiet_end=time(23, 59)),
                Chat(id=-12, title="Limit", quiet_start=time(0), quiet_end=time(0)),
                Chat(id=-13, title="O’yin", quiet_start=time(0), quiet_end=time(0)),
                Chat(id=-14, title="Uzun", quiet_start=time(0), quiet_end=time(0)),
            ]
        )
        (await session.get(Chat, -1)).quiet_start = time(0)
        (await session.get(Chat, -1)).quiet_end = time(0)
        session.add_all(AdDelivery(chat_id=-12, sent_at=now - timedelta(hours=1)) for _ in range(3))
        session.add(AdDelivery(chat_id=-1, sent_at=now - timedelta(days=5)))
    games = {-13: 2, -14: 99}

    def main(chat_id):
        if games.get(chat_id, 0) > 0:
            games[chat_id] -= 1
            return GameView(1, chat_id, "quiz", "running", {}, 1, None)
        return None

    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)

    service.sleep = sleep
    with patch.object(runtime.game_cache, "main", side_effect=main):
        assert await service.start("<i>Ish bor</i>")
        await runtime.effects.drain()
    report = texts.announcement_report({"sent": 2, "quiet": 1, "cap": 1, "busy": 1})
    assert any(isinstance(m, SendMessage) and m.text == report for m in transport.methods)
    group_sends = sorted(
        m.chat_id
        for m in transport.methods
        if isinstance(m, SendMessage) and m.chat_id < 0 and m.text == "<i>Ish bor</i>"
    )
    assert group_sends == [-13, -1]
    assert len(sleeps) == 3
    async with sessions() as session:
        rows = (await session.execute(AdDelivery.__table__.select())).all()
    # The 5-day-old row is pruned; -12 keeps its three, -1 and -13 gain one each.
    assert sorted(row.chat_id for row in rows) == [-13, -12, -12, -12, -1]


async def test_confirm_batches_priority_forbidden_skipped_and_gap(game_app, sessions, fake_clock):
    feed, transport, runtime = game_app
    service = runtime.announcements
    async with sessions.begin() as session:
        for chat in (await session.execute(Chat.__table__.select())).all():
            (await session.get(Chat, chat.id)).quiet_start = time(0)
            (await session.get(Chat, chat.id)).quiet_end = time(0)
        session.add_all(
            Chat(id=-idx, title="Sinov", quiet_start=time(0), quiet_end=time(0))
            for idx in range(2, BATCH_SIZE + 4)
        )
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

    async def deliver(chat_id, draft):
        if chat_id == -2:
            async with sessions.begin() as session:
                (await session.get(Chat, -2)).is_active = False
        return await original_deliver(chat_id, draft)

    with (
        patch.object(transport, "make_request", side_effect=request),
        patch.object(runtime.sender, "send", side_effect=queue),
        patch.object(service, "deliver", side_effect=deliver),
    ):
        await asyncio.gather(feed(choice(confirm, 123)), feed(choice(confirm, 123)))
        await runtime.effects.drain()
    # -1 (fixture group) plus -3..-(BATCH_SIZE+3); -2 became inactive before sending.
    expected = BATCH_SIZE + 2
    assert priorities == [Priority.ANNOUNCEMENT] * expected
    assert all(Priority.ANNOUNCEMENT > value for value in (Priority.BULK, Priority.GAME))
    assert len(group_attempts) == len({target for target, _, _ in group_attempts}) == expected
    assert (
        max(when for _, when, _ in group_attempts) - min(when for _, when, _ in group_attempts) >= 1
    )
    assert all(body == "&lt;i&gt;Xabar&lt;/i&gt;" for _, _, body in group_attempts)
    report = texts.announcement_report({"sent": expected - 1, "failed": 1, "skipped": 1})
    assert any(
        isinstance(m, SendMessage) and m.chat_id == 123 and m.text == report
        for m in transport.methods
    )
    async with sessions() as session:
        assert not (await session.get(Chat, -3)).is_active

    # Without a gap the owner may send again right away; a configured gap persists restarts.
    assert await service.start("yana")
    await runtime.effects.drain()
    persisted_at = utc_now()
    clock = lambda: persisted_at + timedelta(minutes=29)  # noqa: E731
    gapped = Announcements(
        sessions, service.bot, service.sender, service.effects, 123, clock=clock, min_gap_minutes=30
    )
    assert not await gapped.start("too soon")
    later = lambda: persisted_at + timedelta(minutes=31)  # noqa: E731
    first = Announcements(
        sessions, service.bot, service.sender, service.effects, 123, clock=later, min_gap_minutes=30
    )
    second = Announcements(
        sessions, service.bot, service.sender, service.effects, 123, clock=later, min_gap_minutes=30
    )
    results = await asyncio.gather(first.start("next"), second.start("same time"))
    assert sorted(results) == [False, True]
    await runtime.effects.drain()
