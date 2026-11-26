"""Validated environment configuration; credentials never appear in repr/errors."""

import re
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from aiogram.utils.token import TokenValidationError, validate_token
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    database_url: SecretStr = SecretStr("sqlite+aiosqlite:///./oqibat.db")

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except Exception:
            raise ValueError("Invalid DATABASE_URL") from None
        if url.drivername not in {"sqlite+aiosqlite", "postgresql+asyncpg"}:
            raise ValueError("Use sqlite+aiosqlite or postgresql+asyncpg")
        if not url.database:
            raise ValueError("DATABASE_URL must include a database")
        return value


class Settings(DatabaseSettings):
    bot_token: SecretStr
    bot_name: str | None = Field(default=None, min_length=1, max_length=64)
    bot_username: str
    instagram_handle: str = ""
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    owner_id: int = Field(gt=0)
    environment: Literal["development", "lite", "production"] = "development"
    db_pool_size: int = Field(default=15, ge=10, le=20)
    use_webhook: bool = False
    webhook_url: str | None = None
    webhook_secret: SecretStr | None = None
    webhook_host: str = "127.0.0.1"
    webhook_port: int = Field(default=8080, ge=1, le=65535)
    result_cards_enabled: bool = True
    ads_max_per_chat_per_day: int = Field(default=3, ge=1, le=24)
    ads_min_gap_minutes: int = Field(default=0, ge=0, le=1440)
    ads_respect_quiet_hours: bool = True
    webapp_url: str | None = None

    @field_validator("bot_name", mode="before")
    @classmethod
    def normalize_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("webapp_url", mode="before")
    @classmethod
    def validate_webapp_url(cls, value):
        if value is None or not str(value).strip():
            return None
        value = str(value).strip()
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in {"/webapp", "/webapp/"}
        ):
            raise ValueError("WEBAPP_URL must be HTTPS with /webapp and no credentials/query")
        return value

    @model_validator(mode="after")
    def validate_runtime(self):
        if self.environment == "lite" and (
            not self.database_url.get_secret_value().startswith("sqlite+aiosqlite://")
            or self.use_webhook
            or self.webapp_url
        ):
            raise ValueError("Lite requires SQLite and polling with WEBAPP_URL empty")
        if self.environment == "production" and not self.database_url.get_secret_value().startswith(
            "postgresql+asyncpg://"
        ):
            raise ValueError("Production requires PostgreSQL")
        if self.use_webhook:
            url = urlsplit(self.webhook_url or "")
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.password
                or url.query
                or url.fragment
                or url.path in {"", "/"}
            ):
                raise ValueError("WEBHOOK_URL must be HTTPS with a non-root path and no query")
            secret = self.webhook_secret.get_secret_value() if self.webhook_secret else ""
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
                raise ValueError("WEBHOOK_SECRET must contain 1-256 letters, digits, _ or -")
            if self.webapp_url and url.path.startswith("/webapp"):
                raise ValueError("Webhook path must not overlap the Mini App namespace")
        return self

    @field_validator("bot_token")
    @classmethod
    def validate_bot_token(cls, value: SecretStr) -> SecretStr:
        try:
            validate_token(value.get_secret_value())
        except TokenValidationError:
            raise ValueError("Invalid BOT_TOKEN") from None
        return value

    @field_validator("bot_username", "instagram_handle", mode="before")
    @classmethod
    def normalize_handle(cls, value: str | None) -> str:
        return (value or "").strip().removeprefix("@")

    @field_validator("bot_username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", value):
            raise ValueError("Invalid BOT_USERNAME")
        if not value.lower().endswith("bot"):
            raise ValueError("BOT_USERNAME must end with bot")
        return value

    @field_validator("instagram_handle")
    @classmethod
    def validate_instagram_handle(cls, value: str) -> str:
        if value and not re.fullmatch(r"[A-Za-z0-9_.]{1,30}", value):
            raise ValueError("Invalid INSTAGRAM_HANDLE")
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        return value.upper()


DEFAULT_TIMEZONE = ZoneInfo("Asia/Tashkent")
