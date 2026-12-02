"""HTTP adapters: authenticate every API call and verify live Telegram membership."""

import asyncio
import logging
import re

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiohttp import web

from bot import texts
from bot.db.models import Chat
from bot.services import webapp_data
from bot.services.webapp_auth import Identity, InitDataError, validate_init_data
from bot.services.word_game import WordError

STATE_KEY = web.AppKey("oqibat_webapp", dict)
IDENTITY_KEY = web.RequestKey("oqibat_identity", Identity)
logger = logging.getLogger(__name__)


def member_allowed(member):
    return member.status in {"creator", "administrator", "member"} or (
        member.status == "restricted" and bool(getattr(member, "is_member", False))
    )


@web.middleware
async def middleware(request, handler):
    if not request.path.startswith("/webapp"):
        return await handler(request)
    state = request.app[STATE_KEY]
    api = request.path.startswith("/webapp/api/")
    try:
        if api:
            identity = validate_init_data(
                request.headers.get("X-Telegram-Init-Data", ""),
                state["settings"].bot_token.get_secret_value(),
            )
            request[IDENTITY_KEY] = identity
            try:
                async with asyncio.timeout(1):
                    await state["slots"].acquire()
            except TimeoutError:
                raise web.HTTPServiceUnavailable() from None
            try:
                async with asyncio.timeout(10):
                    response = await handler(request)
            finally:
                state["slots"].release()
        else:
            response = await handler(request)
    except InitDataError as error:
        response = web.json_response(
            {"error": texts.WEB_COPY["expired" if str(error) == "expired" else "auth_error"]},
            status=401,
        )
    except web.HTTPException as error:
        label = {
            400: "bad_request",
            403: "forbidden",
            404: "not_found",
            405: "read_only",
            503: "busy",
        }.get(error.status, "error")
        response = web.json_response({"error": texts.WEB_COPY[label]}, status=error.status)
    except (TimeoutError, TelegramRetryAfter) as error:
        if isinstance(error, TelegramRetryAfter):
            sender = state["runtime"].sender
            sender.limiter.pause(None, sender.clock.now() + error.retry_after)
            sender._wake.set()
        response = web.json_response(
            {"error": texts.WEB_COPY["busy"]}, status=503, headers={"Retry-After": "10"}
        )
    except Exception:
        logger.exception("Mini App request failed")
        response = web.json_response({"error": texts.WEB_COPY["error"]}, status=500)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; "
        "connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
        "frame-ancestors https://*.telegram.org https://telegram.org https://t.me"
    )
    return response


async def group_for(request):
    state = request.app[STATE_KEY]
    raw = request.query.get("chat_id", "")
    if not re.fullmatch(r"-[0-9]{1,19}", raw) or not -(2**63) <= int(raw) < 0:
        raise web.HTTPBadRequest()
    runtime = state["runtime"]
    target = runtime.locks.resolve(int(raw))
    async with runtime.sessions() as session:
        chat = await session.get(Chat, target)
    if not chat or not chat.is_active or not chat.bot_is_admin:
        raise web.HTTPForbidden()
    if runtime.sender.limiter.global_pause > runtime.sender.clock.now():
        raise web.HTTPServiceUnavailable()
    try:
        async with asyncio.timeout(5):
            member = await state["bot"].get_chat_member(target, request[IDENTITY_KEY].user_id)
    except (TelegramForbiddenError, TelegramBadRequest):
        raise web.HTTPForbidden() from None
    if not member_allowed(member):
        raise web.HTTPForbidden()
    return chat


async def profile(request):
    runtime = request.app[STATE_KEY]["runtime"]
    data = await webapp_data.profile(runtime.sessions, request[IDENTITY_KEY])
    data["avatar"] = (
        await runtime.cards.avatars.encoded(data["id"])
        if data["id"] not in runtime.owner_tools.deleted
        else None
    )
    return web.json_response(data)


async def leaderboard(request):
    scope = request.query.get("scope", "season")
    if scope not in {"season", "all"}:
        raise web.HTTPBadRequest()
    chat = await group_for(request)
    runtime = request.app[STATE_KEY]["runtime"]
    data = await webapp_data.leaderboard(runtime, chat, scope)
    avatars = await asyncio.gather(
        *(runtime.cards.avatars.encoded(item["id"]) for item in data["items"])
    )
    for item, avatar in zip(data["items"], avatars, strict=True):
        item["avatar"] = avatar
    return web.json_response(data)


async def achievements(request):
    chat = await group_for(request)
    runtime = request.app[STATE_KEY]["runtime"]
    return web.json_response(
        await webapp_data.achievements(runtime.sessions, chat, request[IDENTITY_KEY].user_id)
    )


async def json_body(request):
    if request.content_type != "application/json":
        raise web.HTTPBadRequest()
    try:
        data = await request.json()
    except ValueError:
        raise web.HTTPBadRequest() from None
    if not isinstance(data, dict):
        raise web.HTTPBadRequest()
    return data


def word_error(error):
    return web.json_response({"error": texts.WEB_COPY.get(str(error), texts.WEB_COPY["error"])},
                             status=400)


def playable(request):
    runtime = request.app[STATE_KEY]["runtime"]
    if request[IDENTITY_KEY].user_id in runtime.owner_tools.deleted:
        raise web.HTTPForbidden()
    return runtime


async def word_state(request):
    runtime = playable(request)
    return web.json_response(await runtime.word_games.state(request[IDENTITY_KEY]))


async def word_guess(request):
    runtime = playable(request)
    data = await json_body(request)
    try:
        state = await runtime.word_games.guess(request[IDENTITY_KEY], data.get("guess"))
    except WordError as error:
        return word_error(error)
    return web.json_response(state)


async def word_share(request):
    runtime = playable(request)
    chat = await group_for(request)
    try:
        result = await runtime.word_games.share(request[IDENTITY_KEY], chat)
    except WordError as error:
        return word_error(error)
    return web.json_response(result)


async def add_button(request):
    """Prepare a request_chat button so WebApp.requestChat can add the bot as admin."""
    from bot.services.mini_app import prepare_add_button

    state = request.app[STATE_KEY]
    playable(request)
    prepared = await prepare_add_button(state["bot"], request[IDENTITY_KEY].user_id)
    return web.json_response({"id": prepared})


async def story_link(request):
    from bot.services.mini_app import story_url

    state = request.app[STATE_KEY]
    playable(request)
    return web.json_response(
        {
            "url": story_url(state["settings"], request[IDENTITY_KEY].user_id),
            "text": texts.WEB_COPY["story_text"].format(bot=state["settings"].bot_username),
            "link": f"https://t.me/{state['settings'].bot_username}",
        }
    )


async def story_card(request):
    from bot.services.mini_app import render_story, verify_story

    state = request.app[STATE_KEY]
    user_id = verify_story(
        state["settings"],
        request.match_info.get("user", ""),
        request.match_info.get("expires", ""),
        request.match_info.get("signature", ""),
    )
    runtime = state["runtime"]
    if user_id is None or user_id in runtime.owner_tools.deleted:
        raise web.HTTPNotFound()
    payload = await render_story(runtime, state["settings"], user_id)
    if payload is None:
        raise web.HTTPNotFound()
    response = web.Response(body=payload, content_type="image/png")
    return response
