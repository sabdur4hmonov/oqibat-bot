"""Phase 31 growth features: birthdays, ambassadors, sources and the weekly group league.

Pure parsing/ranking helpers are unit-testable without Telegram; services follow the
existing rules: per-chat locks for writes, ledger-only points, Sender for every send.
"""

import re
import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from bot import texts
from bot.db.models import Chat, Membership, PointEvent, User
from bot.services.sender import Priority
from bot.utils.time import after_quiet, is_quiet, utc_now

LEAGUE_TZ = "Asia/Tashkent"
LEAGUE_CACHE_SECONDS = 600
SOURCE_PATTERN = re.compile(r"[a-z0-9_]{1,32}")
BIRTHDAY_PATTERN = re.compile(r"(\d{1,2})[./\-](\d{1,2})")


def parse_birthday(raw):
    """Return (day, month) for "15.03", "5/3" or "05-03"; reject impossible dates."""
    if not isinstance(raw, str):
        return None
    match = BIRTHDAY_PATTERN.fullmatch(raw.strip())
    if not match:
        return None
    day, month = int(match.group(1)), int(match.group(2))
    try:
        date(2000, month, day)  # leap year, so 29.02 is accepted
    except ValueError:
        return None
    return day, month


def is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def birthday_days(today):
    """Birthdays celebrated today: 29 February is celebrated on 28 February otherwise."""
    days = {(today.day, today.month)}
    if today.month == 2 and today.day == 28 and not is_leap(today.year):
        days.add((29, 2))
    return days


def parse_source(raw):
    if not isinstance(raw, str):
        return None
    value = raw.strip().lower()
    return value if SOURCE_PATTERN.fullmatch(value) else None


def league_week_start(now):
    zone = ZoneInfo(LEAGUE_TZ)
    local = now.astimezone(zone)
    monday = local.date() - timedelta(days=local.weekday())
    return datetime.combine(monday, datetime.min.time(), zone).astimezone(UTC)


def rank_of(ranking, chat_id):
    for index, (current, *_rest) in enumerate(ranking, 1):
        if current == chat_id:
            return index
    return None


class Birthdays:
    def __init__(self, runtime, bot):
        self.runtime, self.bot = runtime, bot

    async def save(self, tg_user, value):
        async with self.runtime.sessions.begin() as session:
            user = await session.get(User, tg_user.id)
            if user is None:
                user = User(id=tg_user.id, first_name=tg_user.first_name or "")
                session.add(user)
            user.first_name, user.username = tg_user.first_name or "", tg_user.username
            if value is None:
                user.birthday_day = user.birthday_month = None
            else:
                user.birthday_day, user.birthday_month = value

    async def current(self, user_id):
        async with self.runtime.sessions() as session:
            user = await session.get(User, user_id)
        return (user.birthday_day, user.birthday_month) if user else (None, None)

    async def post(self, chat, now):
        """Scheduler hook (once a day per chat). Points are idempotent per user and year."""
        from bot.services.points import record_event

        runtime = self.runtime
        generation = runtime.sender.generations.get(chat.id, 0)
        async with runtime.locks.hold(chat.id) as chat_id:
            async with runtime.sessions.begin() as session:
                current = await session.get(Chat, chat_id)
                if current is None or not current.is_active or not current.bot_is_admin:
                    return True
                if is_quiet(now, current.tz, current.quiet_start, current.quiet_end):
                    return after_quiet(now, current.tz, current.quiet_start, current.quiet_end)
                today = now.astimezone(ZoneInfo(current.tz)).date()
                days = birthday_days(today)
                rows = (
                    await session.execute(
                        select(User.id, User.first_name, User.birthday_day, User.birthday_month)
                        .join(Membership, Membership.user_id == User.id)
                        .where(
                            Membership.chat_id == chat_id,
                            Membership.opted_in.is_(True),
                            Membership.is_active.is_(True),
                            User.birthday_month.in_({month for _, month in days}),
                        )
                        .order_by(User.id)
                        .limit(50)
                    )
                ).all()
                people = [
                    (row.id, row.first_name)
                    for row in rows
                    if (row.birthday_day, row.birthday_month) in days
                ]
                if not people:
                    return True
                for user_id, _ in people:
                    await record_event(
                        session,
                        chat_id,
                        user_id,
                        texts.BIRTHDAY_POINTS,
                        "birthday",
                        f"bday:{today.year}",
                    )
        if generation != runtime.sender.generations.get(chat_id, 0):
            return True
        sent = await runtime.sender.send(
            chat_id,
            lambda: self.bot.send_message(chat_id, texts.birthday_post(people)),
            priority=Priority.BULK,
        )
        return sent is not None


class Ambassadors:
    def __init__(self, runtime, bot, bot_username):
        self.runtime, self.bot, self.bot_username = runtime, bot, bot_username

    def invite_link(self):
        return (
            f"https://t.me/{self.bot_username}?startgroup=add"
            "&admin=restrict_members+delete_messages+pin_messages"
        )

    async def count(self, user_id):
        async with self.runtime.sessions() as session:
            return await session.scalar(
                select(func.count())
                .select_from(Chat)
                .where(Chat.added_by == user_id, Chat.is_active.is_(True), Chat.id < 0)
            )

    async def remember_source(self, tg_user, raw):
        """First-touch attribution for links like t.me/<bot>?start=ig; never overwritten."""
        source = parse_source(raw)
        if source is None:
            return None
        async with self.runtime.sessions.begin() as session:
            user = await session.get(User, tg_user.id)
            if user is None:
                user = User(id=tg_user.id, first_name=tg_user.first_name or "")
                session.add(user)
            if user.source is None:
                user.source = source
        return source

    async def owner_summary(self):
        async with self.runtime.sessions() as session:
            sources = (
                await session.execute(
                    select(User.source, func.count())
                    .where(User.source.is_not(None))
                    .group_by(User.source)
                    .order_by(func.count().desc(), User.source)
                    .limit(10)
                )
            ).all()
            ambassadors = (
                await session.execute(
                    select(User.first_name, func.count(Chat.id))
                    .join(Chat, Chat.added_by == User.id)
                    .where(Chat.is_active.is_(True), Chat.id < 0)
                    .group_by(User.id, User.first_name)
                    .order_by(func.count(Chat.id).desc(), User.id)
                    .limit(5)
                )
            ).all()
        return [tuple(row) for row in sources], [tuple(row) for row in ambassadors]


class League:
    """Weekly cross-group ranking computed from the ledger and cached for ten minutes."""

    def __init__(self, runtime, clock=time.monotonic):
        self.runtime, self.clock = runtime, clock
        self.cache = None

    async def ranking(self, now=None):
        now = now or utc_now()
        since = league_week_start(now)
        if (
            self.cache
            and self.cache[0] == since
            and self.clock() - self.cache[1] < LEAGUE_CACHE_SECONDS
        ):
            return self.cache[2]
        total = func.sum(PointEvent.delta)
        async with self.runtime.sessions() as session:
            rows = (
                await session.execute(
                    select(Chat.id, Chat.title, Chat.league_visible, total.label("score"))
                    .join(PointEvent, PointEvent.chat_id == Chat.id)
                    .where(
                        PointEvent.created_at >= since,
                        PointEvent.delta > 0,
                        Chat.is_active.is_(True),
                        Chat.bot_is_admin.is_(True),
                        Chat.id < 0,
                    )
                    .group_by(Chat.id, Chat.title, Chat.league_visible)
                    .order_by(total.desc(), Chat.id)
                    .limit(10_000)
                )
            ).all()
        ranking = [(row.id, row.title, row.league_visible, int(row.score)) for row in rows]
        self.cache = (since, self.clock(), ranking)
        return ranking

    def invalidate(self):
        self.cache = None

    async def standing(self, chat_id, now=None):
        ranking = await self.ranking(now)
        rank = rank_of(ranking, chat_id)
        score = ranking[rank - 1][3] if rank else 0
        return rank, score, len(ranking)

    async def text(self, chat_id, title, now=None):
        ranking = await self.ranking(now)
        rank = rank_of(ranking, chat_id)
        rows = [
            (label if visible or current == chat_id else texts.LEAGUE_HIDDEN, score)
            for current, label, visible, score in ranking[:10]
        ]
        score = ranking[rank - 1][3] if rank else 0
        return texts.league_text(rows, rank, score, len(ranking), title)

    async def set_visible(self, chat_id, visible):
        async with self.runtime.locks.hold(chat_id) as chat_id:
            async with self.runtime.sessions.begin() as session:
                chat = await session.get(Chat, chat_id)
                if chat is None:
                    return False
                chat.league_visible = visible
        self.invalidate()
        return True
