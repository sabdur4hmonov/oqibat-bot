"""Thin private owner/privacy commands; confirmation always belongs to its requester."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts
from bot.services.announcements import announcement_body


async def privacy(message, bot, sender):
    await sender.send(message.chat.id, lambda: bot.send_message(message.chat.id, texts.PRIVACY))


async def stats(message, bot, sender, owner_tools, activity):
    if message.from_user.id != owner_tools.owner_id:
        content = texts.OWNER_ONLY
    else:
        await activity.flush()
        content = texts.owner_stats(await owner_tools.stats())
    await sender.send(message.chat.id, lambda: bot.send_message(message.chat.id, content))


async def erase_request(message, bot, sender, owner_tools):
    token = owner_tools.confirm(message.from_user.id)
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=texts.ERASE_CONFIRM, callback_data=f"erase:{token}")]
        ]
    )
    await sender.send(
        message.chat.id,
        lambda: bot.send_message(message.chat.id, texts.ERASE_WARNING, reply_markup=keyboard),
    )


async def erase_confirm(callback, bot, sender, owner_tools):
    if (
        not callback.message
        or callback.message.chat.type != "private"
        or callback.message.chat.id != callback.from_user.id
    ):
        await sender.answer_callback_query(
            bot, callback.id, text=texts.ERASE_EXPIRED, show_alert=True
        )
        return
    # Answer immediately before potentially expensive deletion and buffer/lock coordination.
    await sender.answer_callback_query(bot, callback.id, text=texts.ERASE_WORKING)
    success = await owner_tools.erase(callback.from_user.id, callback.data.removeprefix("erase:"))
    await sender.send(
        callback.from_user.id,
        lambda: bot.edit_message_text(
            texts.ERASE_DONE if success else texts.ERASE_EXPIRED,
            chat_id=callback.from_user.id,
            message_id=callback.message.message_id,
            reply_markup=None,
        ),
    )


async def selftest(message, live_tools, bot, sender):
    result = live_tools.start(message)
    if result:
        await sender.send(message.chat.id, lambda: bot.send_message(message.chat.id, result))


async def fast_mode(message, command, live_tools, bot, sender):
    result = await live_tools.fast(message, (command.args or "").strip().lower())
    await sender.send(message.chat.id, lambda: bot.send_message(message.chat.id, result))


async def announce(message, command, announcements, bot, sender):
    chat_id = message.chat.id
    is_owner = message.from_user.id == announcements.owner_id
    body = announcement_body(command.args) if is_owner else None
    if body is None:
        text = texts.ANNOUNCEMENT_USAGE if is_owner else texts.OWNER_ONLY
        await sender.send(chat_id, lambda: bot.send_message(chat_id, text))
        return
    draft = announcements.preview(body)
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.ANNOUNCEMENT_SEND, callback_data=f"elon:s:{draft.token}"
                ),
                InlineKeyboardButton(
                    text=texts.ANNOUNCEMENT_CANCEL, callback_data=f"elon:c:{draft.token}"
                ),
            ]
        ]
    )
    preview = await sender.send(
        chat_id,
        lambda: bot.send_message(
            chat_id, texts.ANNOUNCEMENT_PREVIEW.format(text=body), reply_markup=keyboard
        ),
    )
    if preview:
        draft.message_id = preview.message_id


async def announce_action(callback, announcements, bot, sender):
    message = callback.message
    if (
        not message
        or message.chat.type != "private"
        or callback.from_user.id != announcements.owner_id
        or message.chat.id != announcements.owner_id
    ):
        await sender.answer_callback_query(bot, callback.id, text=texts.OWNER_ONLY, show_alert=True)
        return
    _, action, token = callback.data.split(":", 2)
    body = announcements.take(token, message.message_id) if action in {"s", "c"} else None
    if body is None:
        await sender.answer_callback_query(
            bot, callback.id, text=texts.ANNOUNCEMENT_EXPIRED, show_alert=True
        )
        return
    await sender.answer_callback_query(bot, callback.id)
    if action == "c":
        text = texts.ANNOUNCEMENT_CANCELLED
    else:
        text = (
            texts.ANNOUNCEMENT_STARTED
            if await announcements.start(body)
            else texts.ANNOUNCEMENT_LIMIT
        )
    await sender.send(
        message.chat.id,
        lambda: bot.edit_message_text(text, chat_id=message.chat.id, message_id=message.message_id),
    )


def create_router():
    router = Router(name="owner_privacy")
    router.message.register(privacy, Command("maxfiylik"))
    router.message.register(stats, F.chat.type == "private", Command("stats"))
    router.message.register(announce, F.chat.type == "private", Command("elon"))
    router.callback_query.register(announce_action, F.data.regexp(r"^elon:[sc]:[\w-]+$"))
    router.message.register(
        erase_request, F.chat.type == "private", Command("malumotlarimni_ochir")
    )
    router.callback_query.register(erase_confirm, F.data.startswith("erase:"))
    router.message.register(selftest, F.chat.type.in_({"group", "supergroup"}), Command("selftest"))
    router.message.register(
        fast_mode, F.chat.type.in_({"group", "supergroup"}), Command("tezrejim")
    )
    return router
