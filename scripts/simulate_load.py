"""Isolated scheduler benchmark. Never reads/writes the configured application DB."""

import argparse
import asyncio
import os
import sys
import tempfile
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import func, insert, select  # noqa: E402

from bot.config import Settings  # noqa: E402
from bot.db.models import Chat, Membership, User  # noqa: E402
from bot.db.session import create_engine, create_session_factory  # noqa: E402
from bot.services.runtime import ScaleRuntime  # noqa: E402
from bot.services.scheduler import Scheduler  # noqa: E402
from bot.utils.time import utc_now  # noqa: E402


def report_memory(stage):
    status = Path("/proc/self/status")
    if not status.is_file():
        print(f"memory_stage={stage} rss=unavailable_on_this_platform")
        return
    memory = {}
    for line in status.read_text().splitlines():
        field, _, value = line.partition(":")
        if field in {"VmRSS", "VmHWM"}:
            memory[field] = int(value.split()[0]) / 1024
    print(f"memory_stage={stage} rss_mib={memory['VmRSS']:.1f} peak_rss_mib={memory['VmHWM']:.1f}")


async def simulate(url: str, count: int, ticks: int, *, lite: bool = False) -> None:
    engine = create_engine(url, sqlite_wal=lite)
    sessions = create_session_factory(engine)
    now = utc_now()
    async with AsyncExitStack() as stack:
        stack.push_async_callback(engine.dispose)
        async with sessions.begin() as session:
            for start in range(0, count, 500):
                indexes = range(start, min(start + 500, count))
                await session.execute(
                    insert(Chat),
                    [
                        {
                            "id": -1000000000000 - i,
                            "title": f"Simulation {i}",
                            "bot_is_admin": True,
                            "next_daily_at": now - timedelta(seconds=1),
                            "next_challenge_at": now - timedelta(seconds=1),
                            "next_weekly_at": now - timedelta(seconds=1),
                        }
                        for i in indexes
                    ],
                )
                if lite:
                    await session.execute(
                        insert(User), [{"id": i + 1, "first_name": "Sinov"} for i in indexes]
                    )
                    await session.execute(
                        insert(Membership),
                        [
                            {"chat_id": -1000000000000 - i, "user_id": i + 1, "opted_in": True}
                            for i in indexes
                        ],
                    )

        async def simulated_work(chat, tick_now):
            return True  # Benchmark scheduling/DB work; deliberately no Telegram I/O.

        hooks = {kind: simulated_work for kind in ("daily", "challenge", "weekly")}
        if lite:
            settings = Settings(
                _env_file=None,
                bot_token="123456789:offline_benchmark",
                bot_username="LoadSimulationBot",
                instagram_handle="load.simulation",
                owner_id=1,
                environment="lite",
                use_webhook=False,
                webapp_url=None,
                database_url=url,
            )
            runtime = await stack.enter_async_context(
                ScaleRuntime(sessions, SimpleNamespace(), settings)
            )
            # Drive explicit ticks with no concurrent auto-tick or Telegram traffic.
            for task in runtime.tasks:
                task.cancel()
            await asyncio.gather(*runtime.tasks, return_exceptions=True)
            scheduler = runtime.scheduler
            scheduler.hooks.update(hooks)
            report_memory("runtime_loaded")
        else:
            scheduler = Scheduler(sessions, hooks=hooks)
        total = 0
        print(f"fake_chats={count} database=temporary_sqlite telegram_requests=0")
        for number in range(1, ticks + 1):
            counts = await scheduler.tick(now)
            processed = sum(counts.values())
            total += processed
            print(
                f"tick={number} duration_ms={scheduler.last_tick_duration * 1000:.3f} "
                f"due_items_processed={processed} daily={counts['daily']} "
                f"challenge={counts['challenge']} weekly={counts['weekly']}"
            )
        async with sessions() as session:
            remaining = await session.scalar(
                select(func.count()).select_from(Chat).where(Chat.next_daily_at <= now)
            )
        print(f"total_due_items_processed={total} remaining_due_daily={remaining}")
        if lite:
            report_memory("after_ticks")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chats", type=int, default=5000)
    parser.add_argument("--ticks", type=int, default=1)
    parser.add_argument("--lite", action="store_true", help="WAL, runtime caches and Linux RSS")
    args = parser.parse_args()
    if args.chats <= 0 or args.ticks <= 0:
        parser.error("--chats and --ticks must be positive")
    with tempfile.TemporaryDirectory(prefix="oqibat-load-") as folder:
        url = f"sqlite+aiosqlite:///{(Path(folder) / 'load.db').as_posix()}"
        old_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = url
        try:
            command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
            asyncio.run(simulate(url, args.chats, args.ticks, lite=args.lite))
        finally:
            if old_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = old_url


if __name__ == "__main__":
    main()
