"""Mini App growth helpers: add-to-group button, signed Story cards."""

import asyncio
import hashlib
import hmac
import time
from collections import OrderedDict
from urllib.parse import urlsplit

from aiogram.types import ChatAdministratorRights, KeyboardButton, KeyboardButtonRequestChat
from sqlalchemy import func, select

from bot import texts
from bot.db.models import Achievement, Chat, PointEvent, User
from bot.services.levels import level_for

STORY_TTL = 3600
_rendered = OrderedDict()


def bot_rights():
    """The same rights the startgroup link asks for: restrict, delete and pin."""
    flags = {
        name: False
        for name, field in ChatAdministratorRights.model_fields.items()
        if field.is_required()
    }
    flags.update(can_restrict_members=True, can_delete_messages=True, can_pin_messages=True)
    return ChatAdministratorRights(**flags)


async def prepare_add_button(bot, user_id):
    rights = bot_rights()
    prepared = await bot.save_prepared_keyboard_button(
        user_id=user_id,
        button=KeyboardButton(
            text=texts.WEB_COPY["add_group"],
            request_chat=KeyboardButtonRequestChat(
                request_id=31,
                chat_is_channel=False,
                user_administrator_rights=rights,
                bot_administrator_rights=rights,
                request_title=True,
            ),
        ),
    )
    return prepared.id


def _key(settings):
    return hashlib.sha256(b"story-card:" + settings.bot_token.get_secret_value().encode()).digest()


def sign(settings, user_id, expires):
    return hmac.new(_key(settings), f"{user_id}:{expires}".encode(), hashlib.sha256).hexdigest()[
        :32
    ]


def story_url(settings, user_id, now=None):
    expires = int((now or time.time()) + STORY_TTL)
    base = urlsplit(settings.webapp_url or "https://localhost/webapp")
    return (
        f"{base.scheme}://{base.netloc}/webapp/card/{user_id}/{expires}/"
        f"{sign(settings, user_id, expires)}.png"
    )


def verify_story(settings, user, expires, signature, now=None):
    if not (user.isdigit() and expires.isdigit()) or len(signature) != 32:
        return None
    if int(expires) < (now or time.time()) or int(expires) > (now or time.time()) + STORY_TTL:
        return None
    if not hmac.compare_digest(sign(settings, int(user), int(expires)), signature):
        return None
    return int(user)


async def story_data(sessions, user_id):
    async with sessions() as session:
        user = await session.get(User, user_id)
        if user is None:
            return None
        total = await session.scalar(
            select(func.coalesce(func.sum(PointEvent.delta), 0)).where(
                PointEvent.user_id == user_id
            )
        )
        achievements = await session.scalar(
            select(func.count(func.distinct(Achievement.key))).where(Achievement.user_id == user_id)
        )
        score = func.sum(PointEvent.delta)
        groups = (
            await session.execute(
                select(Chat.title, score.label("points"))
                .join(PointEvent, PointEvent.chat_id == Chat.id)
                .where(PointEvent.user_id == user_id, Chat.id < 0, Chat.is_active.is_(True))
                .group_by(Chat.id, Chat.title)
                .order_by(score.desc(), Chat.id)
                .limit(5)
            )
        ).all()
    return user.first_name, int(total), int(achievements), [(t, int(p)) for t, p in groups]


async def render_story(runtime, settings, user_id):
    from bot.services.cards import render_card

    data = await story_data(runtime.sessions, user_id)
    if data is None:
        return None
    name, total, achievements, groups = data
    level = level_for(total)
    cache_key = (user_id, total, achievements, tuple(groups))
    if cache_key in _rendered:
        _rendered.move_to_end(cache_key)
        return _rendered[cache_key]
    subtitle = (
        f"{texts.WEB_COPY['level']} {level['number']} · {level['title']} · "
        f"{achievements} ta yutuq · {total} ball"
    )
    payload = await asyncio.to_thread(
        render_card,
        name,
        groups,
        settings.bot_username,
        subtitle,
        kind="weekly",
        story=True,
        levels=[texts.WEB_COPY["group"]] * len(groups),
    )
    _rendered[cache_key] = payload
    while len(_rendered) > 64:
        _rendered.popitem(last=False)
    return payload
