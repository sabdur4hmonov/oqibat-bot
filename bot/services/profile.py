"""Best-effort synchronization of the default Telegram bot profile."""

import asyncio
import logging

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

from bot import texts

logger = logging.getLogger(__name__)


async def profile_request(method, **kwargs):
    try:
        return await method(**kwargs, request_timeout=4)
    except (TelegramRetryAfter, TelegramForbiddenError):
        raise  # Shared Sender handles Telegram rate limits and access errors.
    except Exception as error:
        logger.warning("Telegram profile request failed: %s", type(error).__name__)
        return None


async def sync_profile(bot, sender, settings):
    fields = [
        ("description", texts.PROFILE_DESCRIPTION),
        (
            "short_description",
            texts.PROFILE_SHORT.format(instagram=settings.instagram_handle)
            if settings.instagram_handle
            else texts.PROFILE_SHORT_NO_INSTAGRAM,
        ),
    ]
    if settings.bot_name:
        fields.insert(0, ("name", settings.bot_name))
    for field, desired in fields:
        try:
            async with asyncio.timeout(8):
                current = await sender.send(
                    None,
                    lambda field=field: profile_request(getattr(bot, f"get_my_{field}")),
                    report_failures=False,
                )
                if current is None:
                    logger.warning("Telegram bot profile read failed: %s", field)
                elif getattr(current, field) != desired:
                    changed = await sender.send(
                        None,
                        lambda field=field, desired=desired: profile_request(
                            getattr(bot, f"set_my_{field}"), **{field: desired}
                        ),
                        report_failures=False,
                    )
                    if changed is not True:
                        logger.warning("Telegram bot profile update failed: %s", field)
        except Exception as error:
            logger.warning("Telegram bot profile sync failed: %s (%s)", field, type(error).__name__)
