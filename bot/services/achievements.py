"""Ledger-derived streaks and idempotent per-chat milestones; no mutable balance."""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from bot import texts
from bot.db.models import Achievement, Challenge, Chat, PointEvent, User
from bot.services.sender import Priority
from bot.utils.time import is_quiet, utc_now

KEYS = tuple(texts.ACHIEVEMENTS)
# reason -> (minimum delta that counts, ((threshold, key), ...)); counted per chat and user.
COUNTED = {
    "challenge_done": (1, ((1, "first_task"), (10, "tasks10"))),
    "krokodil": (5, ((10, "ten_krok"),)),
    "mafia_win": (1, ((1, "first_mafia_win"), (5, "mafia5"))),
    "mafia_survived": (1, ((3, "survivor3"),)),
    "quiz": (1, ((1, "first_quiz"), (25, "quiz25"))),
    "duel": (1, ((5, "duel5"),)),
    "rps": (1, ((10, "rps10"),)),
    "number": (1, ((5, "number5"),)),
    "math": (1, ((20, "math20"),)),
    "hyj_truth": (1, ((5, "truth5"),)),
    "secret_success": (1, ((1, "secret_win"),)),
    "secret_accuse": (1, ((1, "detective"),)),
    "kim_correct": (1, ((5, "kim5"),)),
    "memory_correct": (1, ((5, "memory5"),)),
    "telephone_submit": (1, ((1, "telephone1"),)),
    "birthday": (1, ((1, "birthday"),)),
    "word": (1, ((1, "word_first"),)),
}
# Krokodil hosts earn exactly +3 when their word is guessed.
HOST_DELTA, HOST_KEY, HOST_THRESHOLD = 3, "krok_host5", 5
POINT_MILESTONES = ((100, "points100"), (500, "points500"), (1000, "points1000"))
TASK_KINDS = {"video_note": "first_video", "voice": "first_voice", "photo": "first_photo"}
STREAKS = ((7, "streak7"), (14, "streak14"), (30, "streak30"))


def milestone_keys(counts, host_count=0, total=0):
    """Pure: achievements earned from positive-event counts per reason and ledger total."""
    keys = []
    for reason, (_, steps) in COUNTED.items():
        keys.extend(key for threshold, key in steps if counts.get(reason, 0) >= threshold)
    if host_count >= HOST_THRESHOLD:
        keys.append(HOST_KEY)
    keys.extend(key for threshold, key in POINT_MILESTONES if total >= threshold)
    return keys


def streak_length(days, end):
    days, result = set(days), 0
    while end in days:
        result += 1
        end -= timedelta(days=1)
    return result


def longest_streak(days):
    best = count = 0
    last = None
    for day in sorted(set(days)):
        count = count + 1 if last is not None and day == last + timedelta(days=1) else 1
        best, last = max(best, count), day
    return best


async def unlock(session, chat, user, key):
    insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    await session.execute(
        insert(Achievement)
        .values(chat_id=chat, user_id=user, key=key, unlocked_at=utc_now())
        .on_conflict_do_nothing(
            index_elements=[Achievement.chat_id, Achievement.user_id, Achievement.key]
        )
    )


async def checkin_milestones(session, chat, user, ref):
    from bot.services.points import record_event

    end = date.fromisoformat(ref.removeprefix("daily:"))
    refs = (
        await session.scalars(
            select(PointEvent.ref_id).where(
                PointEvent.chat_id == chat,
                PointEvent.user_id == user,
                PointEvent.reason == "daily_checkin",
                PointEvent.ref_id >= f"daily:{end - timedelta(days=31)}",
                PointEvent.ref_id <= ref,
            )
        )
    ).all()
    count = streak_length([date.fromisoformat(value[6:]) for value in refs], end)
    if count in (7, 30):
        await record_event(session, chat, user, 3 if count == 7 else 10, "streak_bonus", ref)
    for threshold, key in STREAKS:
        if count >= threshold:
            await unlock(session, chat, user, key)


async def _count(session, chat, user, reason, *, minimum=None, exact=None):
    query = (
        select(func.count())
        .select_from(PointEvent)
        .where(
            PointEvent.chat_id == chat,
            PointEvent.user_id == user,
            PointEvent.reason == reason,
        )
    )
    if exact is not None:
        query = query.where(PointEvent.delta == exact)
    elif minimum is not None:
        query = query.where(PointEvent.delta >= minimum)
    return await session.scalar(query)


async def on_event(session, chat, user, delta, reason, ref):
    if reason == "daily_checkin":
        await checkin_milestones(session, chat, user, ref)
    if delta <= 0:
        return
    if reason == "challenge_done" and ref and ref.startswith("challenge:") and ref[10:].isdigit():
        task = await session.get(Challenge, int(ref[10:]))
        if task and task.kind in TASK_KINDS:
            await unlock(session, chat, user, TASK_KINDS[task.kind])
    if reason == "krokodil" and delta == HOST_DELTA:
        if await _count(session, chat, user, reason, exact=HOST_DELTA) >= HOST_THRESHOLD:
            await unlock(session, chat, user, HOST_KEY)
    if reason == "word" and ref and ref.startswith("word:") and ref.count(":") == 2:
        if ref.rsplit(":", 1)[1].isdigit() and int(ref.rsplit(":", 1)[1]) <= 3:
            await unlock(session, chat, user, "word_fast")
    rule = COUNTED.get(reason)
    if rule and delta >= rule[0]:
        steps = rule[1]
        if len(steps) == 1 and steps[0][0] == 1:
            await unlock(session, chat, user, steps[0][1])
        else:
            count = await _count(session, chat, user, reason, minimum=rule[0])
            for threshold, key in steps:
                if count >= threshold:
                    await unlock(session, chat, user, key)
    total = await session.scalar(
        select(func.coalesce(func.sum(PointEvent.delta), 0)).where(
            PointEvent.chat_id == chat, PointEvent.user_id == user
        )
    )
    for threshold, key in POINT_MILESTONES:
        if total >= threshold:
            await unlock(session, chat, user, key)


class Achievements:
    def __init__(self, runtime):
        self.runtime = runtime

    async def list(self, chat, user, *, reconcile=False):
        async with self.runtime.locks.hold(chat) as chat:
            async with self.runtime.sessions.begin() as session:
                if reconcile:
                    events = (
                        await session.execute(
                            select(PointEvent.reason, PointEvent.delta, PointEvent.ref_id).where(
                                PointEvent.chat_id == chat, PointEvent.user_id == user
                            )
                        )
                    ).all()
                    counts = {}
                    for row in events:
                        rule = COUNTED.get(row.reason)
                        if rule and row.delta >= rule[0]:
                            counts[row.reason] = counts.get(row.reason, 0) + 1
                    keys = milestone_keys(
                        counts,
                        sum(
                            row.reason == "krokodil" and row.delta == HOST_DELTA
                            for row in events
                        ),
                        sum(row.delta for row in events),
                    )
                    kinds = (
                        await session.scalars(
                            select(Challenge.kind)
                            .where(
                                Challenge.chat_id == chat,
                                Challenge.user_id == user,
                                Challenge.status == "done",
                            )
                            .distinct()
                        )
                    ).all()
                    keys.extend(TASK_KINDS[kind] for kind in kinds if kind in TASK_KINDS)
                    keys.extend(
                        "word_fast"
                        for row in events
                        if row.reason == "word"
                        and row.ref_id
                        and row.ref_id.count(":") == 2
                        and row.ref_id.rsplit(":", 1)[1].isdigit()
                        and int(row.ref_id.rsplit(":", 1)[1]) <= 3
                    )
                    best = longest_streak(
                        date.fromisoformat(row.ref_id[6:])
                        for row in events
                        if row.reason == "daily_checkin"
                        and row.ref_id
                        and row.ref_id.startswith("daily:")
                    )
                    keys.extend(key for threshold, key in STREAKS if best >= threshold)
                    for key in set(keys):
                        await unlock(session, chat, user, key)
                return (
                    await session.scalars(
                        select(Achievement)
                        .where(Achievement.chat_id == chat, Achievement.user_id == user)
                        .order_by(Achievement.key)
                    )
                ).all()

    async def announce(self, now):
        async with self.runtime.sessions() as session:
            rows = (
                await session.scalars(
                    select(Achievement)
                    .where(Achievement.claimed_at.is_(None))
                    .order_by(Achievement.unlocked_at)
                    .limit(500)
                )
            ).all()
        grouped = defaultdict(list)
        for row in rows:
            grouped[row.chat_id].append(row)
        for chat_id, batch in grouped.items():
            generation = self.runtime.sender.generations.get(chat_id, 0)
            async with self.runtime.locks.hold(chat_id) as chat_id:
                async with self.runtime.sessions.begin() as session:
                    chat = await session.get(Chat, chat_id)
                    if (
                        not chat
                        or not chat.is_active
                        or not chat.bot_is_admin
                        or is_quiet(now, chat.tz, chat.quiet_start, chat.quiet_end)
                    ):
                        continue
                    items = []
                    for row in batch[:10]:
                        current = await session.get(Achievement, (chat_id, row.user_id, row.key))
                        if current is None or current.claimed_at:
                            continue
                        current.claimed_at = now  # Accepted loss for low-priority announcements.
                        user = await session.get(User, row.user_id)
                        if user and row.unlocked_at >= now - timedelta(hours=6):
                            items.append((row.user_id, user.first_name, row.key))
            if not items or generation != self.runtime.sender.generations.get(chat_id, 0):
                continue
            sent = await self.runtime.sender.send(
                chat_id,
                lambda chat_id=chat_id, items=items: self.runtime.game_hub.bot.send_message(
                    chat_id, texts.achievement_batch(items)
                ),
                priority=Priority.BULK,
            )
            if sent is not None:
                async with self.runtime.sessions.begin() as session:
                    for user, _, key in items:
                        row = await session.get(Achievement, (chat_id, user, key))
                        if row:
                            row.announced_at = now
