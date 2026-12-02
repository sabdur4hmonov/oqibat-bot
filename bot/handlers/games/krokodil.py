from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, EphemeralMessageParameters, Message

from bot import texts
from bot.services.sender import Priority


async def start(message: Message, krokodil_game, bot, sender):
    error = await krokodil_game.start(message)
    if error:
        await sender.send(
            message.chat.id,
            lambda: bot.send_message(message.chat.id, error),
            priority=Priority.GAME,
        )


async def show_word(query: CallbackQuery, sender, bot, answer):
    """Bot API 10.2 ephemeral reply: the word stays on the host's screen, nobody else sees it."""
    chat_id = query.message.chat.id
    return await sender.send(
        chat_id,
        lambda: bot.send_message(
            chat_id=chat_id,
            text=texts.escape(answer),
            ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=query.id),
        ),
        priority=Priority.GAME,
        report_failures=False,
    )


async def button(query: CallbackQuery, krokodil_game, sender, bot):
    answer = await krokodil_game.callback(query)
    if (
        (query.data or "").startswith("kw:")
        and query.message is not None
        and answer not in {texts.KROK_HOST_ONLY, texts.GAME_BUTTON_EXPIRED}
    ):
        await show_word(query, sender, bot, answer)
    # The popup stays too: ephemeral delivery is best-effort and older clients lack it.
    await sender.answer_callback_query(bot, query.id, text=answer, show_alert=True)


def create_router():
    router = Router(name="krokodil")
    router.message.register(start, F.chat.type.in_({"group", "supergroup"}), Command("krokodil"))
    router.callback_query.register(button, F.data.regexp(r"^k[ws]:"))
    return router
