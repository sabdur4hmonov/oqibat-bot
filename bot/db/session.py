"""Engine/session lifecycle. Only Alembic creates or changes tables."""

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine


def create_engine(
    database_url: str, *, pool_size: int = 15, sqlite_wal: bool = False
) -> AsyncEngine:
    options = (
        {"pool_size": pool_size, "max_overflow": 0} if database_url.startswith("postgresql") else {}
    )
    engine = create_async_engine(database_url, pool_pre_ping=True, hide_parameters=True, **options)
    if engine.dialect.name == "sqlite":
        wal = sqlite_wal and make_url(database_url).database != ":memory:"

        @event.listens_for(engine.sync_engine, "connect")
        def configure_sqlite(dbapi_connection, connection_record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.execute("PRAGMA foreign_keys=ON")
                if wal:
                    cursor.execute("PRAGMA journal_mode")
                    if cursor.fetchone()[0] != "wal":
                        cursor.execute("PRAGMA journal_mode=WAL")
                        if cursor.fetchone()[0] != "wal":
                            raise RuntimeError("Could not enable SQLite WAL")
            finally:
                cursor.close()

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
