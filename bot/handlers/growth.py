"""Phase 31 Telegram I/O: birthdays, group league, ambassadors and Mini App chat sharing."""

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import texts
from bot.services.growth import parse_birthday


async def birthday_command(message: Message, bot: Bot, sender, birthdays, command: CommandObject):
    if message.from_user is None or message.from_user.is_bot:
        return
    args = (command.args or "").strip().lower()
    if not args:
        day, month = await birthdays.current(message.from_user.id)
        text = texts.birthday_current(day, month)
    elif args in {"ochir", "o’chir", "o'chir", "uchir"}:
        await birthdays.save(message.from_user, None)
        text = texts.BIRTHDAY_CLEARED
    else:
        value = parse_birthday(args)
        if value is None:
            text = texts.BIRTHDAY_INVALID
        else:
            await birthdays.save(message.from_user, value)
            text = texts.birthday_saved(*value)
    await sender.send(message.chat.id, lambda: bot.send_message(message.chat.id, text))


def league_keyboard(visible):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.LEAGUE_HIDE_BUTTON if visible else texts.LEAGUE_SHOW_BUTTON,
                    callback_data="lg:0" if visible else "lg:1",
                )
            ]
        ]
    )


async def league_command(message: Message, bot: Bot, sender, league, groups, checkins):
    await checkins.flush()
    chat = await groups.get(message.chat.id)
    if chat is None:
        return
    text = await league.text(chat.id, chat.title or "")
    await sender.send(
        message.chat.id,
        lambda: bot.send_message(
            message.chat.id, text, reply_markup=league_keyboard(chat.league_visible)
        ),
    )


async def league_toggle(query: CallbackQuery, bot: Bot, sender, league, admins):
    if query.message is None or query.message.chat.type not in {"group", "supergroup"}:
        return
    chat_id = query.message.chat.id
    try:
        is_admin = query.from_user.id in await admins.get(chat_id)
    except Exception:
        is_admin = False
    if not is_admin:
        await sender.answer_callback_query(
            bot, query.id, text=texts.LEAGUE_ADMIN_ONLY, show_alert=True
        )
        return
    visible = query.data == "lg:1"
    await league.set_visible(chat_id, visible)
    await sender.answer_callback_query(bot, query.id, text=texts.LEAGUE_TOGGLED[visible])
    await sender.send(
        chat_id,
        lambda: bot.edit_message_reply_markup(
            chat_id=chat_id,
            message_id=query.message.message_id,
            reply_markup=league_keyboard(visible),
        ),
    )


async def ambassador_command(message: Message, bot: Bot, sender, ambassadors):
    if message.from_user is None:
        return
    count = await ambassadors.count(message.from_user.id)
    text = texts.ambassador_text(count, ambassadors.invite_link())
    await sender.send(message.chat.id, lambda: bot.send_message(message.chat.id, text))


async def chat_shared(message: Message, bot: Bot, sender):
    """The Mini App add button (request_chat) reports the chosen group here."""
    await sender.send(
        message.chat.id, lambda: bot.send_message(message.chat.id, texts.CHAT_SHARED_THANKS)
    )


def create_router() -> Router:
    router = Router(name="growth")
    router.message.register(birthday_command, Command("tugilgankun"))
    router.message.register(
        league_command, Command("liga"), F.chat.type.in_({"group", "supergroup"})
    )
    router.message.register(ambassador_command, Command("elchi"), F.chat.type == "private")
    router.message.register(chat_shared, F.chat_shared, F.chat.type == "private")
    router.callback_query.register(league_toggle, F.data.in_({"lg:0", "lg:1"}))
    return router
