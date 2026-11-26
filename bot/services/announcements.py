"""Single owner preview and bounded broadcast batches via the shared Sender."""

import asyncio
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from bot import texts
from bot.db.models import AnnouncementLimit, Chat
from bot.services.sender import Priority
from bot.utils.time import utc_now

logger = logging.getLogger(__name__)
BATCH_SIZE = 25
COOLDOWN = timedelta(hours=24)
DRAFT_LIFETIME = timedelta(minutes=10)
SKIPPED = object()


def announcement_body(value):
    value = (value or "").strip()
    if value and len(value.encode("utf-16-le")) // 2 <= 3000:
        return escape(value)
    return None


@dataclass
class Draft:
    token: str
    body: str
    expires_at: datetime
    message_id: int | None = None


class Announcements:
    def __init__(self, sessions, bot, sender, effects, owner_id, *, clock=utc_now):
        self.sessions = sessions
        self.bot = bot
        self.sender = sender
        self.effects = effects
        self.owner_id = owner_id
        self.clock = clock
        self.draft = None
        self.running = False

    def preview(self, body):
        self.draft = Draft(secrets.token_urlsafe(12), body, self.clock() + DRAFT_LIFETIME)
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
        return draft.body

    async def start(self, body):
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
                where=AnnouncementLimit.started_at <= now - COOLDOWN,
            ).returning(AnnouncementLimit.id)
            accepted = (await session.scalar(claim)) is not None
        if accepted:
            self.running = True
            self.effects.start(self.broadcast(body, now))
        return accepted

    async def deliver(self, chat_id, body):
        # Check group state before reserving an outbound slot. The actual
        # Telegram request starts immediately once Sender grants that slot.
        async with self.sessions() as session:
            active = await session.scalar(select(Chat.is_active).where(Chat.id == chat_id))
        if not active:
            return SKIPPED

        async def send():
            # A migrated source should not send a second copy to the destination.
            if self.sender.resolve_chat(chat_id) != chat_id:
                return SKIPPED
            return await self.bot.send_message(chat_id, body, request_timeout=15)

        return await self.sender.send(chat_id, send, priority=Priority.ANNOUNCEMENT)

    async def broadcast(self, body, started_at):
        sent = failed = skipped = 0
        interrupted = False
        query = (
            select(Chat.id)
            .where(Chat.is_active.is_(True), Chat.id < 0, Chat.created_at <= started_at)
            .order_by(Chat.id)
            .limit(BATCH_SIZE)
        )
        try:
            last_id = None
            while True:
                async with self.sessions() as session:
                    batch = query if last_id is None else query.where(Chat.id > last_id)
                    ids = (await session.scalars(batch)).all()
                if not ids:
                    break
                last_id = ids[-1]
                outcomes = await asyncio.gather(*(self.deliver(chat_id, body) for chat_id in ids))
                for outcome in outcomes:
                    if outcome is SKIPPED:
                        skipped += 1
                    elif outcome is None:
                        failed += 1
                    else:
                        sent += 1
        except Exception as error:
            interrupted = True
            logger.error("Owner broadcast interrupted (%s)", type(error).__name__)
        finally:
            self.running = False
        report = texts.ANNOUNCEMENT_REPORT.format(sent=sent, failed=failed, skipped=skipped)
        if interrupted:
            report += "\n" + texts.ANNOUNCEMENT_INTERRUPTED
        await self.sender.send(
            self.owner_id,
            lambda: self.bot.send_message(self.owner_id, report),
            priority=Priority.BULK,
        )
