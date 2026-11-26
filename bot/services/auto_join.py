"""Zero-friction joining: playing a game is enough to join the group's davra.

Before, every player had to press "O’yinga qo’shilish" or send /qoshilish first and was
told "join first" otherwise. Now the first time someone starts a game, presses a game
button, answers a quiz or opens a private game link, they are joined automatically and the
group sees one short notice. Members who left with /chiqish are never re-enrolled.
"""

import logging
from html import escape

from bot import texts
from bot.db.models import Membership
from bot.games.private_input import parse_payload
from bot.services.sender import Priority
from bot.utils.admin import member_is_active

logger = logging.getLogger(__name__)

GAME_COMMANDS = frozenset(
    {
        "viktorina",
        "duel",
        "tanla",
        "krokodil",
        "hyj",
        "mafia",
        "yashirin",
        "kimaytdi",
        "telefon",
        "eslaysizmi",
        "fosh",
        "tqq",
        "toshqaychiqogoz",
        "sontop",
        "matematika",
    }
)
# Game buttons in groups. Settings, setup, admin hide, story and the join button are not here.
GAME_CALLBACK_PREFIXES = ("da:", "dg:", "hc:", "hg:", "kw:", "ks:", "mf:", "pg:", "qm:", "rp:")


def command_name(text):
    if not text or not text.startswith("/"):
        return None
    return text.split(maxsplit=1)[0][1:].split("@", 1)[0].lower()


class AutoJoin:
    def __init__(self, runtime):
        self.runtime = runtime

    async def ensure(self, chat_id, user, *, verify=False):
        """Make ``user`` a participant of ``chat_id`` unless they explicitly opted out."""
        runtime = self.runtime
        if user is None or user.is_bot or chat_id >= 0:
            return False
        if runtime.participants.contains(chat_id, user.id):
            return True
        async with runtime.sessions() as session:
            member = await session.get(Membership, (chat_id, user.id))
        if member is not None and member.opted_out_at is not None:
            return False
        bot = runtime.game_hub.bot
        if verify:
            try:
                if not member_is_active(await bot.get_chat_member(chat_id, user.id)):
                    return False
            except Exception:
                return False
        if not await runtime.groups.membership(chat_id, user, opted_in=True):
            return False
        notice = texts.AUTO_JOINED.format(name=escape(user.first_name or ""))
        runtime.effects.start(
            runtime.sender.send(
                chat_id, lambda: bot.send_message(chat_id, notice), priority=Priority.GAME
            )
        )
        return True

    def _private_game_chat(self, payload):
        parsed = parse_payload(payload)
        if not parsed:
            return None
        _, game_id = parsed
        game = self.runtime.game_cache.get(game_id)
        return game.chat_id if game else None

    async def before(self, event):
        """Called for every update before its handler; never raises."""
        try:
            message, query, answer = event.message, event.callback_query, event.poll_answer
            if message and message.from_user and message.chat.type in {"group", "supergroup"}:
                if command_name(message.text) in GAME_COMMANDS:
                    await self.ensure(message.chat.id, message.from_user)
            elif message and message.from_user and message.chat.type == "private":
                name = command_name(message.text)
                parts = (message.text or "").split(maxsplit=1)
                if name == "start" and len(parts) == 2:
                    chat_id = self._private_game_chat(parts[1].strip())
                    if chat_id is not None:
                        await self.ensure(chat_id, message.from_user, verify=True)
            elif (
                query
                and query.message
                and query.message.chat.type in {"group", "supergroup"}
                and (query.data or "").startswith(GAME_CALLBACK_PREFIXES)
            ):
                await self.ensure(query.message.chat.id, query.from_user)
            elif answer and answer.user:
                game_id = self.runtime.game_cache.by_poll.get(answer.poll_id)
                game = self.runtime.game_cache.get(game_id) if game_id else None
                if game is not None:
                    await self.ensure(game.chat_id, answer.user)
        except Exception:
            logger.exception("Auto-join failed; the update continues normally")
