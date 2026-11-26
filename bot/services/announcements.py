"""Owner ads/announcements: any message type, optional URL button, safe per-group delivery.

The owner composes the ad as a normal private message to the bot (text, photo, video,
voice... with formatting and links) and replies to it with /elon. The bot copies that exact
message to every active group through the shared Sender at the lowest priority, so games
are never slowed down. Groups are protected by a per-chat daily cap, quiet hours and by
waiting until a running game ends.
"""

import asyncio
import logging
import re
import secrets
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape
from urllib.parse import urlsplit

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from bot import texts
from bot.db.models import AdDelivery, AnnouncementLimit, Chat
from bot.services.sender import Priority
from bot.utils.time import is_quiet, utc_now

logger = logging.getLogger(__name__)
BATCH_SIZE = 25
DRAFT_LIFETIME = timedelta(minutes=10)
CAP_WINDOW = timedelta(hours=24)
DELIVERY_RETENTION = timedelta(days=3)
# Chats with a running game are retried until the game ends (bounded).
DEFER_INTERVAL = 60.0
DEFER_ROUNDS = 20

SENT = "sent"
FAILED = "failed"
SKIPPED = "skipped"
QUIET = "quiet"
CAPPED = "cap"
BUSY = "busy"

_BUTTON = re.compile(r"^(?P<text>[^|\n]{1,40}?)\s*\|\s*(?P<url>\S+)$")


def announcement_body(value):
    value = (value or "").strip()
    if value and len(value.encode("utf-16-le")) // 2 <= 3000:
        return escape(value)
    return None


def _valid_url(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme in {"http", "https"}:
        return bool(parts.hostname) and not parts.username and not parts.password
    return parts.scheme == "tg" and bool(parts.netloc or parts.path)


def parse_button(line):
    """'Tugma matni | https://havola' -> (text, url); None when the line is not a button."""
    match = _BUTTON.match((line or "").strip())
    if not match:
        return None
    text, url = match["text"].strip(), match["url"].strip()
    if not text or len(url) > 512 or not _valid_url(url):
        return None
    return text, url


def parse_command(args):
    """Split /elon arguments into (escaped body or None, button or None, ok).

    A last line shaped like ``Matn | https://...`` becomes a URL button. ``ok`` is False
    when that line looks like a button (has ``|``) but is malformed.
    """
    raw = (args or "").strip()
    if not raw:
        return None, None, True
    lines = raw.splitlines()
    last = lines[-1].strip()
    button = parse_button(last)
    if button is not None:
        lines = lines[:-1]
    elif "|" in last and ("http" in last or "tg://" in last):
        return None, None, False
    body = announcement_body("\n".join(lines))
    return body, button, True


def button_markup(button):
    if button is None:
        return None
    text, url = button
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, url=url)]])


@dataclass
class Draft:
    token: str
    body: str | None
    expires_at: datetime
    message_id: int | None = None
    source_message_id: int | None = None
    button: tuple[str, str] | None = None


class Announcements:
    def __init__(
        self,
        sessions,
        bot,
        sender,
        effects,
        owner_id,
        *,
        clock=utc_now,
        games=None,
        max_per_chat=3,
        min_gap_minutes=0,
        respect_quiet=True,
    ):
        self.sessions = sessions
        self.bot = bot
        self.sender = sender
        self.effects = effects
        self.owner_id = owner_id
        self.clock = clock
        self.games = games
        self.max_per_chat = max_per_chat
        self.cooldown = timedelta(minutes=min_gap_minutes)
        self.respect_quiet = respect_quiet
        self.draft = None
        self.running = False
        self.defer_interval = DEFER_INTERVAL
        self.defer_rounds = DEFER_ROUNDS
        self.sleep = asyncio.sleep

    def preview(self, body=None, *, source_message_id=None, button=None):
        self.draft = Draft(
            secrets.token_urlsafe(12),
            body,
            self.clock() + DRAFT_LIFETIME,
            source_message_id=source_message_id,
            button=button,
        )
        return self.draft

    def take(self, token, message_id):
        draft = self.draft
        if (
            draft is None
            or draft.token != token
            or draft.message_id != message_id
            or self.clock() >= draft.expires_at
        ):
            return None
        self.draft = None
        return draft

    async def active_groups(self):
        async with self.sessions() as session:
            return await session.scalar(
                select(func.count()).select_from(Chat).where(Chat.is_active.is_(True), Chat.id < 0)
            )

    def render(self, chat_id, draft, *, request_timeout=15):
        """The Telegram call that shows this ad in ``chat_id`` (also used for the preview)."""
        markup = button_markup(draft.button)
        if draft.source_message_id is not None:
            return self.bot.copy_message(
                chat_id,
                self.owner_id,
                draft.source_message_id,
                reply_markup=markup,
                request_timeout=request_timeout,
            )
        return self.bot.send_message(
            chat_id, draft.body, reply_markup=markup, request_timeout=request_timeout
        )

    async def start(self, draft):
        if isinstance(draft, str):
            draft = Draft("", draft, self.clock())
        if self.running:
            return False
        now = self.clock()
        async with self.sessions.begin() as session:
            dialect = session.get_bind().dialect.name
            insert = pg_insert if dialect == "postgresql" else sqlite_insert
            claim = insert(AnnouncementLimit).values(id=1, started_at=now)
            claim = claim.on_conflict_do_update(
                index_elements=[AnnouncementLimit.id],
                set_={"started_at": now},
                where=AnnouncementLimit.started_at <= now - self.cooldown,
            ).returning(AnnouncementLimit.id)
            accepted = (await session.scalar(claim)) is not None
        if accepted and not self.running:
            self.running = True
            self.effects.start(self.broadcast(draft, now))
            return True
        return False

    def _busy(self, chat_id):
        if self.games is None:
            return False
        game = self.games.main(chat_id)
        return game is not None and game.status in {"lobby", "running"}

    async def deliver(self, chat_id, draft):
        now = self.clock()
        async with self.sessions() as session:
            chat = (
                await session.execute(
                    select(Chat.is_active, Chat.tz, Chat.quiet_start, Chat.quiet_end).where(
                        Chat.id == chat_id
                    )
                )
            ).first()
            if chat is None or not chat.is_active:
                return SKIPPED
            if self.respect_quiet and is_quiet(now, chat.tz, chat.quiet_start, chat.quiet_end):
                return QUIET
            recent = await session.scalar(
                select(func.count())
                .select_from(AdDelivery)
                .where(AdDelivery.chat_id == chat_id, AdDelivery.sent_at > now - CAP_WINDOW)
            )
        if recent >= self.max_per_chat:
            return CAPPED
        if self._busy(chat_id):
            return BUSY

        async def send():
            # A migrated source should not send a second copy to the destination.
            if self.sender.resolve_chat(chat_id) != chat_id:
                return SKIPPED
            if self._busy(chat_id):
                return BUSY
            return await self.render(chat_id, draft)

        result = await self.sender.send(chat_id, send, priority=Priority.ANNOUNCEMENT)
        if result in {SKIPPED, BUSY}:
            return result
        if result is None:
            return FAILED
        async with self.sessions.begin() as session:
            session.add(AdDelivery(chat_id=chat_id, sent_at=self.clock()))
        return SENT

    async def _deliver_many(self, ids, draft, counts):
        outcomes = await asyncio.gather(*(self.deliver(chat_id, draft) for chat_id in ids))
        busy = []
        for chat_id, outcome in zip(ids, outcomes, strict=True):
            if outcome == BUSY:
                busy.append(chat_id)
            else:
                counts[outcome] += 1
        return busy

    async def broadcast(self, draft, started_at):
        counts = Counter()
        busy = []
        interrupted = False
        query = (
            select(Chat.id)
            .where(Chat.is_active.is_(True), Chat.id < 0, Chat.created_at <= started_at)
            .order_by(Chat.id)
            .limit(BATCH_SIZE)
        )
        try:
            async with self.sessions.begin() as session:
                await session.execute(
                    delete(AdDelivery).where(AdDelivery.sent_at < started_at - DELIVERY_RETENTION)
                )
            last_id = None
            while True:
                async with self.sessions() as session:
                    batch = query if last_id is None else query.where(Chat.id > last_id)
                    ids = (await session.scalars(batch)).all()
                if not ids:
                    break
                last_id = ids[-1]
                busy += await self._deliver_many(ids, draft, counts)
            for _ in range(self.defer_rounds):
                if not busy:
                    break
                await self.sleep(self.defer_interval)
                pending, busy = busy, []
                for start in range(0, len(pending), BATCH_SIZE):
                    busy += await self._deliver_many(
                        pending[start : start + BATCH_SIZE], draft, counts
                    )
        except Exception as error:
            interrupted = True
            logger.error("Owner broadcast interrupted (%s)", type(error).__name__)
        finally:
            self.running = False
        counts[BUSY] += len(busy)
        report = texts.announcement_report(counts)
        if interrupted:
            report += "\n" + texts.ANNOUNCEMENT_INTERRUPTED
        await self.sender.send(
            self.owner_id,
            lambda: self.bot.send_message(self.owner_id, report),
            priority=Priority.BULK,
        )
