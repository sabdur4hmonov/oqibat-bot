"""Create a checked, atomic SQLite backup while the bot is running."""

import argparse
import os
import re
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot import texts  # noqa: E402

BACKUP_NAME = re.compile(r"oqibat-\d{8}T\d{12}Z\.sqlite3")


def backup(source: Path, directory: Path, *, now: datetime | None = None) -> Path:
    now = now or datetime.now(UTC)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory / f"oqibat-{now:%Y%m%dT%H%M%S%fZ}.sqlite3"
    deadline = time.monotonic() + 120

    def progress(*_):
        if time.monotonic() >= deadline:
            raise TimeoutError("SQLite backup deadline reached")

    fd, temporary = tempfile.mkstemp(prefix=".oqibat-", suffix=".tmp", dir=directory)
    os.close(fd)
    try:
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as reader,
            closing(sqlite3.connect(temporary)) as writer,
        ):
            reader.backup(writer, pages=256, progress=progress, sleep=0.1)
            writer.execute("PRAGMA journal_mode=DELETE")
            if writer.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise RuntimeError("SQLite backup integrity check failed")
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)

    cutoff = (now - timedelta(days=14)).timestamp()
    for path in directory.iterdir():
        if (
            path != target
            and BACKUP_NAME.fullmatch(path.name)
            and path.is_file()
            and not path.is_symlink()
            and path.stat().st_mtime < cutoff
        ):
            path.unlink()
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        backup(args.database, args.directory)
    except (OSError, RuntimeError, sqlite3.Error):
        print(texts.SQLITE_BACKUP_BAD, file=sys.stderr)
        return 1
    print(texts.SQLITE_BACKUP_OK)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
