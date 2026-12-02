"""Kun so’zi service: server-side checks, one row per user/day, one group share per day."""

import asyncio
from collections import OrderedDict
from datetime import UTC
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import texts
from bot.db.models import User, WordGame
from bot.games import word
from bot.services.sender import Priority
from bot.utils.time import utc_now

WORD_TZ = "Asia/Tashkent"


class WordError(Exception):
    """Carries a WEB_COPY key for the Mini App."""


def today(now=None):
    return (now or utc_now()).astimezone(ZoneInfo(WORD_TZ)).date()


class WordGames:
    def __init__(self, runtime, bot, settings):
        self.runtime, self.bot, self.settings = runtime, bot, settings
        token = settings.bot_token.get_secret_value() if settings else "oqibat-local"
        self.secret = ("kun-sozi:" + token).encode()
        self.user_locks = OrderedDict()

    def answer(self, day):
        return word.answer_for(day, self.secret)

    def _lock(self, user_id):
        lock = self.user_locks.pop(user_id, None) or asyncio.Lock()
        self.user_locks[user_id] = lock
        while len(self.user_locks) > 2048:
            oldest, existing = next(iter(self.user_locks.items()))
            if existing.locked():
                break
            self.user_locks.pop(oldest)
        return lock

    def view(self, day, row):
        answer = self.answer(day)
        guesses = list(row.guesses) if row else []
        finished = bool(row and row.finished_at)
        return {
            "date": day.isoformat(),
            "length": word.LENGTH,
            "max": word.MAX_GUESSES,
            "guesses": [{"word": g, "marks": word.evaluate(g, answer)} for g in guesses],
            "finished": finished,
            "solved": bool(row and row.solved),
            "answer": answer if finished else None,
            "shared": bool(row and row.shared_at),
        }

    async def state(self, identity, now=None):
        day = today(now)
        async with self.runtime.sessions() as session:
            row = await session.get(WordGame, (identity.user_id, day))
            return self.view(day, row)

    async def guess(self, identity, raw, now=None):
        value = word.normalize(raw)
        if value is None:
            raise WordError("word_invalid")
        day = today(now)
        async with self._lock(identity.user_id):
            async with self.runtime.sessions.begin() as session:
                user = await session.get(User, identity.user_id)
                if user is None:
                    session.add(
                        User(
                            id=identity.user_id,
                            first_name=identity.first_name or "",
                            username=identity.username,
                        )
                    )
                    await session.flush()
                row = await session.get(WordGame, (identity.user_id, day))
                if row is None:
                    row = WordGame(user_id=identity.user_id, local_date=day, guesses=[])
                    session.add(row)
                if row.finished_at is None:
                    guesses = [*row.guesses, value]
                    row.guesses = guesses
                    row.solved = value == self.answer(day)
                    if row.solved or len(guesses) >= word.MAX_GUESSES:
                        row.finished_at = utc_now()
                await session.flush()
                return self.view(day, row)

    async def share(self, identity, chat, now=None):
        """Post the emoji grid (never letters) to a verified group and award points once."""
        from bot.services.points import record_event

        day = today(now)
        runtime = self.runtime
        async with self._lock(identity.user_id):
            async with runtime.locks.hold(chat.id) as chat_id:
                async with runtime.sessions.begin() as session:
                    row = await session.get(WordGame, (identity.user_id, day))
                    if row is None or row.finished_at is None:
                        raise WordError("bad_request")
                    if row.shared_at is not None:
                        raise WordError("word_already_shared")
                    row.shared_chat_id, row.shared_at = chat_id, utc_now()
                    attempts = len(row.guesses)
                    points = word.points_for(row.solved, attempts)
                    if points:
                        await record_event(
                            session,
                            chat_id,
                            identity.user_id,
                            points,
                            "word",
                            f"word:{day.isoformat()}:{attempts}",
                        )
                    user = await session.get(User, identity.user_id)
                    name = user.first_name if user else identity.first_name
                    text = texts.word_share(
                        name,
                        attempts,
                        row.solved,
                        word.grid(row.guesses, self.answer(day)),
                        f"https://t.me/{self.settings.bot_username}",
                        points,
                    )
        keyboard = None
        if self.settings.webapp_url:
            keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="🧩 " + texts.WEB_COPY["word_title"],
                            url=f"https://t.me/{self.settings.bot_username}?startapp={chat_id}",
                        )
                    ]
                ]
            )
        await runtime.sender.send(
            chat_id,
            lambda: self.bot.send_message(chat_id, text, reply_markup=keyboard),
            priority=Priority.GAME,
        )
        return {"shared": True, "points": points, "at": utc_now().astimezone(UTC).isoformat()}
