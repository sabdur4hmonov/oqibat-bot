import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import text

from bot import texts
from bot.config import Settings
from bot.db.session import create_engine
from bot.keyboards.private import group_keyboard, private_keyboard
from bot.services.profile import sync_profile
from bot.services.sender import Sender
from scripts import check_env
from scripts.backup_sqlite import backup
from scripts.brand_assets import generate

ROOT = Path(__file__).resolve().parents[1]


def test_example_profile_settings_and_telegram_limits(monkeypatch):
    for key in ("BOT_TOKEN", "BOT_NAME", "BOT_USERNAME", "INSTAGRAM_HANDLE", "ENVIRONMENT"):
        monkeypatch.delenv(key, raising=False)
    config = Settings(_env_file=ROOT / ".env.example")
    assert config.bot_name == "Oqibat | Davrakash"
    assert config.bot_username == "OqibatDavraBot"
    assert config.instagram_handle == "oqibat.davra"
    assert config.webapp_url is None and not config.use_webhook
    assert len(texts.PROFILE_DESCRIPTION) <= 512 and texts.SLOGAN in texts.PROFILE_DESCRIPTION
    assert len(texts.PROFILE_SHORT.format(instagram="x" * 30)) <= 120
    assert "@oqibat.davra" in texts.PROFILE_SHORT.format(instagram=config.instagram_handle)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(config.model_dump() | {"bot_name": "x" * 65}))


async def test_matching_profile_is_unchanged_and_failure_still_syncs_other_fields(settings, caplog):
    config = settings.model_copy(update={"bot_name": "Davra test"})
    short = texts.PROFILE_SHORT.format(instagram=config.instagram_handle)
    bot = SimpleNamespace(
        get_my_name=AsyncMock(return_value=SimpleNamespace(name=config.bot_name)),
        get_my_description=AsyncMock(
            return_value=SimpleNamespace(description=texts.PROFILE_DESCRIPTION)
        ),
        get_my_short_description=AsyncMock(return_value=SimpleNamespace(short_description=short)),
        set_my_name=AsyncMock(return_value=True),
        set_my_description=AsyncMock(return_value=True),
        set_my_short_description=AsyncMock(return_value=True),
    )
    sender = Sender(None)
    try:
        await sync_profile(bot, sender, config)
        for setter in (bot.set_my_name, bot.set_my_description, bot.set_my_short_description):
            setter.assert_not_awaited()
        bot.get_my_name.return_value = SimpleNamespace(name="Old")
        bot.set_my_name.return_value = False
        bot.get_my_short_description.return_value = SimpleNamespace(short_description="Old")
        await sync_profile(bot, sender, config)
        assert "profile update failed: name" in caplog.text
        bot.set_my_short_description.assert_awaited_once_with(
            short_description=short, request_timeout=4
        )
    finally:
        await sender.close()


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_domainless_polling_has_no_private_or_group_mini_app_buttons(settings, empty):
    config = Settings(_env_file=None, **(settings.model_dump() | {"webapp_url": empty}))
    for menu in (private_keyboard(config), group_keyboard(config, -42)):
        buttons = [button for row in menu.inline_keyboard for button in row]
        assert [button.text for button in buttons] == [texts.ADD_TO_GROUP]
        assert all(button.web_app is None and "startapp" not in button.url for button in buttons)


@pytest.mark.parametrize(
    "overrides",
    [
        {"database_url": "postgresql+asyncpg://fake@localhost/fake"},
        {"use_webhook": True},
        {"webapp_url": "https://example.invalid/webapp"},
    ],
)
def test_lite_rejects_non_lite_settings(settings, overrides):
    with pytest.raises(ValidationError, match="Lite requires"):
        Settings(_env_file=None, **(settings.model_dump() | {"environment": "lite"} | overrides))


async def test_lite_connections_enable_wal_and_busy_timeout(database_url):
    engine = create_engine(database_url, sqlite_wal=True)
    try:
        async with engine.connect() as first, engine.connect() as second:
            for connection in (first, second):
                assert await connection.scalar(text("PRAGMA journal_mode")) == "wal"
                assert await connection.scalar(text("PRAGMA busy_timeout")) == 5000
                assert await connection.scalar(text("PRAGMA foreign_keys")) == 1
    finally:
        await engine.dispose()


async def test_offline_env_check_skips_telegram_with_example_token(
    database_url, tmp_path, monkeypatch
):
    (tmp_path / ".env").write_bytes((ROOT / ".env.example").read_bytes())
    telegram = AsyncMock(side_effect=AssertionError("offline Telegram access"))
    monkeypatch.setattr(check_env, "check_telegram", telegram)
    output = []
    assert await check_env.check_environment(tmp_path, output.append, offline=True) == 0
    telegram.assert_not_awaited()
    assert texts.ENV_OFFLINE in output and texts.ENV_SCHEMA_OK in output


def test_online_sqlite_backup_reads_committed_wal_and_prunes_after_success(tmp_path):
    source = tmp_path / "live.db"
    directory = tmp_path / "backups"
    directory.mkdir()
    now = datetime(2026, 11, 26, 9, tzinfo=UTC)
    old = directory / "oqibat-20261101T070000000000Z.sqlite3"
    old.touch()
    os.utime(old, ((now - timedelta(days=15)).timestamp(),) * 2)
    unrelated = directory / "other.sqlite3"
    unrelated.touch()
    with pytest.raises(sqlite3.Error):
        backup(source, directory, now=now)
    assert not source.exists() and old.exists() and set(directory.iterdir()) == {old, unrelated}

    with closing(sqlite3.connect(source)) as connection:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        connection.execute("CREATE TABLE sample (item INTEGER)")
        connection.execute("INSERT INTO sample VALUES (42)")
        connection.commit()
        path = backup(source, directory, now=now)
        assert not old.exists() and unrelated.exists()
        with closing(sqlite3.connect(path)) as restored:
            assert restored.execute("SELECT item FROM sample").fetchall() == [(42,)]
            assert restored.execute("PRAGMA quick_check").fetchone() == ("ok",)


def test_regenerates_all_six_brand_formats(tmp_path):
    generate(tmp_path, "Davra sinovi", "TestDavraBot", "davra.sinov")
    expected = {
        "bot-avatar": (640, 640),
        "instagram-profile": (1080, 1080),
        "instagram-add": (1080, 1350),
        "instagram-games": (1080, 1350),
        "instagram-weekly": (1080, 1350),
        "instagram-story": (1080, 1920),
    }
    assert {p.stem for p in tmp_path.glob("*.png")} == expected.keys()
    for name, size in expected.items():
        with Image.open(tmp_path / f"{name}.png") as image:
            assert image.size == size
            if name in {"bot-avatar", "instagram-profile"}:
                assert image.getpixel((0, 0)) == image.getpixel((0, size[1] // 2))
