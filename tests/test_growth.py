"""Phase 31: birthdays, Elchi attribution, sources, league, achievements, Kun so’zi, Mini App."""

import time
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.methods import SendMessage
from aiogram.types import Update
from sqlalchemy import func, select
from test_challenge_flows import command_update
from test_easy_games import game_app as game_app
from test_group_flows import tg_user
from test_webapp import http, signed

from bot import texts
from bot.db.models import Achievement, Chat, PointEvent, User, WordGame
from bot.games import word
from bot.services import mini_app
from bot.services.achievements import milestone_keys
from bot.services.growth import (
    birthday_days,
    league_week_start,
    parse_birthday,
    parse_source,
    rank_of,
)
from bot.services.webapp import create_webapp_app
from bot.services.word_game import WordError, today

# 10:30 in Tashkent: outside the default 23:00–08:00 quiet hours.
DAYTIME = datetime(2026, 3, 15, 5, 30, tzinfo=UTC)


def private_update(text, user_id=2, update_id=500):
    command = text.split()[0]
    return Update.model_validate(
        {
            "update_id": update_id,
            "message": {
                "message_id": update_id,
                "date": int(time.time()),
                "chat": {"id": user_id, "type": "private"},
                "from": tg_user(user_id).model_dump(),
                "text": text,
                "entities": [{"type": "bot_command", "offset": 0, "length": len(command)}],
            },
        }
    )


def sent_texts(transport):
    return [m.text for m in transport.methods if isinstance(m, SendMessage)]


# ---------- pure helpers ----------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("15.03", (15, 3)),
        ("5/3", (5, 3)),
        ("05-03", (5, 3)),
        ("29.02", (29, 2)),
        (" 1.12 ", (1, 12)),
        ("31.04", None),
        ("32.01", None),
        ("15.13", None),
        ("0.1", None),
        ("15", None),
        ("15.03.2000", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_birthday(raw, expected):
    assert parse_birthday(raw) == expected


def test_leap_day_birthdays_are_celebrated_on_28_february_in_common_years():
    assert birthday_days(date(2027, 2, 28)) == {(28, 2), (29, 2)}
    assert birthday_days(date(2028, 2, 28)) == {(28, 2)}
    assert birthday_days(date(2028, 2, 29)) == {(29, 2)}
    assert birthday_days(date(2027, 3, 1)) == {(1, 3)}


def test_source_parsing_and_league_week_and_rank():
    assert parse_source("IG") == "ig" and parse_source("tg_ads_1") == "tg_ads_1"
    for bad in ("", "a b", "x" * 33, "ig!", None):
        assert parse_source(bad) is None
    # Wednesday 2026-03-18 12:00 Tashkent → Monday 2026-03-16 00:00 Tashkent (19:00 UTC Sunday).
    start = league_week_start(datetime(2026, 3, 18, 7, tzinfo=UTC))
    assert start == datetime(2026, 3, 15, 19, tzinfo=UTC)
    ranking = [(-5, "A", True, 30), (-1, "B", False, 10)]
    assert rank_of(ranking, -1) == 2 and rank_of(ranking, -9) is None


def test_word_rules_evaluate_counts_and_points():
    assert word.evaluate("kitob", "kitob") == "ggggg"
    assert word.evaluate("salom", "kitob") == "bbbgb"
    # Only one "a" in the answer: one yellow, the duplicate stays grey.
    assert word.evaluate("aabbb", "xaaxx") == "ygbbb"
    assert word.evaluate("aaaaa", "qalam") == "bgbgb"
    assert word.normalize(" KiTob ") == "kitob"
    for bad in ("kito", "kitobs", "o‘rik", "kit0b", "", None):
        assert word.normalize(bad) is None
    assert [word.points_for(True, n) for n in range(1, 7)] == [12, 10, 8, 6, 4, 2]
    assert word.points_for(False, 6) == 0
    assert all(len(w) == 5 and w.isascii() and w.isalpha() for w in word.WORDS)
    assert len(set(word.WORDS)) == len(word.WORDS) >= 140


def test_word_answers_never_repeat_within_a_cycle_and_depend_on_the_secret():
    days = [word.EPOCH + timedelta(days=n) for n in range(len(word.WORDS))]
    first = [word.answer_for(day, b"secret-one") for day in days]
    assert len(set(first)) == len(word.WORDS)
    assert first != [word.answer_for(day, b"secret-two") for day in days]
    grid = word.grid(["salom", "kitob"], "kitob")
    assert grid == "⬜⬜⬜🟩⬜\n🟩🟩🟩🟩🟩" and not any(c.isalpha() for c in grid)


def test_milestone_keys_are_pure_and_threshold_based():
    keys = milestone_keys({"quiz": 25, "duel": 4, "mafia_win": 5}, host_count=5, total=600)
    assert {"first_quiz", "quiz25", "first_mafia_win", "mafia5", "krok_host5"} <= set(keys)
    assert {"points100", "points500"} <= set(keys) and "points1000" not in keys
    assert "duel5" not in keys
    assert set(texts.ACHIEVEMENTS) >= set(keys)
    assert len(texts.ACHIEVEMENTS) >= 25
    assert all(len(key) <= 32 for key in texts.ACHIEVEMENTS)


def test_story_signatures_expire_and_reject_tampering(settings):
    now = 1_800_000_000
    url = mini_app.story_url(settings, 42, now=now)
    _, user, expires, signature = url.rsplit("/", 3)
    signature = signature.removesuffix(".png")
    assert mini_app.verify_story(settings, user, expires, signature, now=now) == 42
    assert mini_app.verify_story(settings, "43", expires, signature, now=now) is None
    assert mini_app.verify_story(settings, user, expires, "0" * 32, now=now) is None
    late = now + mini_app.STORY_TTL + 1
    assert mini_app.verify_story(settings, user, expires, signature, now=late) is None
    assert mini_app.verify_story(settings, "x", expires, signature, now=now) is None


def test_add_button_requests_the_same_admin_rights_as_the_startgroup_link():
    rights = mini_app.bot_rights()
    assert rights.can_restrict_members and rights.can_delete_messages and rights.can_pin_messages
    assert not rights.can_promote_members and not rights.is_anonymous


def test_texts_escape_names_and_never_print_letters_in_shares():
    post = texts.birthday_post([(1, "<Ali>")])
    assert "&lt;Ali&gt;" in post and f"+{texts.BIRTHDAY_POINTS}" in post
    share = texts.word_share("<Vali>", 3, True, "🟩🟩🟩🟩🟩", "https://t.me/OqibatBot", 8)
    assert "&lt;Vali&gt;" in share and "3/6" in share and "+8 ball" in share
    league = texts.league_text([("<G>", 5), (texts.LEAGUE_HIDDEN, 3)], 1, 5, 2, "<G>")
    assert "&lt;G&gt;" in league and "1-o’rin" in league
    assert texts.weekly_league_line(None, 0) == ""
    assert "3-o’rin" in texts.weekly_league_line(3, 9)


# ---------- birthdays ----------


async def test_birthday_command_saves_shows_validates_and_clears(game_app, sessions):
    feed, transport, runtime = game_app
    await feed(command_update("/tugilgankun 15.03", user_id=1))
    assert transport.methods[-1].text == texts.birthday_saved(15, 3)
    async with sessions() as session:
        user = await session.get(User, 1)
        assert (user.birthday_day, user.birthday_month) == (15, 3)
    await feed(command_update("/tugilgankun", message_id=111, user_id=1))
    assert "15.03" in transport.methods[-1].text
    await feed(command_update("/tugilgankun 31.02", message_id=112, user_id=1))
    assert transport.methods[-1].text == texts.BIRTHDAY_INVALID
    await feed(command_update("/tugilgankun ochir", message_id=113, user_id=1))
    assert transport.methods[-1].text == texts.BIRTHDAY_CLEARED
    async with sessions() as session:
        assert (await session.get(User, 1)).birthday_month is None
    # Private chat works too and creates the user row when needed.
    await feed(private_update("/tugilgankun 01.01", user_id=555))
    async with sessions() as session:
        assert (await session.get(User, 555)).birthday_day == 1


async def test_birthday_post_congratulates_opted_in_members_once_per_year(game_app, sessions):
    feed, transport, runtime = game_app
    await feed(command_update("/tugilgankun 15.03", user_id=1))
    await feed(command_update("/tugilgankun 15.03", message_id=111, user_id=2))
    await feed(command_update("/tugilgankun 16.03", message_id=112, user_id=3))
    await feed(command_update("/chiqish", message_id=113, user_id=2))  # opted out: skipped
    async with sessions() as session:
        chat = await session.get(Chat, -1)
        assert chat.next_birthday_at is not None
    before = len(transport.methods)
    assert await runtime.birthdays.post(chat, DAYTIME) is True
    posts = [m for m in transport.methods[before:] if isinstance(m, SendMessage)]
    assert len(posts) == 1 and 'tg://user?id=1"' in posts[0].text
    assert "id=2" not in posts[0].text and "id=3" not in posts[0].text
    assert await runtime.birthdays.post(chat, DAYTIME + timedelta(minutes=5)) is True
    async with sessions() as session:
        points = await session.scalar(
            select(func.count()).select_from(PointEvent).where(PointEvent.reason == "birthday")
        )
        assert points == 1
        assert await session.get(Achievement, (-1, 1, "birthday")) is not None


async def test_birthday_post_waits_for_quiet_hours_and_skips_days_without_birthdays(
    game_app, sessions
):
    feed, transport, runtime = game_app
    await feed(command_update("/tugilgankun 15.03", user_id=1))
    async with sessions() as session:
        chat = await session.get(Chat, -1)
    night = datetime(2026, 3, 14, 19, 30, tzinfo=UTC)  # 00:30 Tashkent
    result = await runtime.birthdays.post(chat, night)
    assert isinstance(result, datetime) and result > night
    before = len(transport.methods)
    assert await runtime.birthdays.post(chat, DAYTIME + timedelta(days=3)) is True
    assert len(transport.methods) == before


async def test_scheduler_runs_the_birthday_job_and_reschedules(game_app, sessions):
    feed, transport, runtime = game_app
    async with sessions.begin() as session:
        chat = await session.get(Chat, -1)
        chat.next_birthday_at = DAYTIME - timedelta(minutes=1)
    calls = []

    async def hook(row, now):
        calls.append(row.id)
        return True

    runtime.scheduler.hooks["birthday"] = hook
    counts = await runtime.scheduler.tick(DAYTIME)
    assert calls == [-1] and counts["birthday"] == 1
    async with sessions() as session:
        assert (await session.get(Chat, -1)).next_birthday_at > DAYTIME


# ---------- Elchi and sources ----------


async def test_first_adder_is_remembered_and_counted_without_points_or_messages(
    game_app, sessions
):
    feed, transport, runtime = game_app
    async with sessions() as session:
        chat = await session.get(Chat, -1)
        assert chat.added_by == 42 and chat.added_at is not None
        assert not (
            await session.scalars(select(PointEvent).where(PointEvent.user_id == 42))
        ).all()
    assert await runtime.ambassadors.count(42) == 1
    await feed(private_update("/elchi", user_id=42))
    text = transport.methods[-1].text
    assert "<b>1</b>" in text and "startgroup=add" in text
    await feed(private_update("/elchi", user_id=7, update_id=501))
    assert "Hali birorta" in transport.methods[-1].text
    summary = await runtime.ambassadors.owner_summary()
    assert summary[1] == [("<Sinov>", 1)]


async def test_start_source_is_first_touch_and_game_links_are_not_sources(game_app, sessions):
    feed, transport, runtime = game_app
    await feed(private_update("/start ig", user_id=9))
    await feed(private_update("/start tg_ads", user_id=9, update_id=501))
    await feed(private_update("/start bad!value", user_id=10, update_id=502))
    async with sessions() as session:
        assert (await session.get(User, 9)).source == "ig"
        assert (await session.get(User, 10)).source is None
    sources, _ = await runtime.ambassadors.owner_summary()
    assert sources == [("ig", 1)]
    owner = private_update("/stats", user_id=123, update_id=503)
    await feed(owner)
    assert "Qayerdan kelishdi" in transport.methods[-1].text


async def test_erasure_removes_word_games_and_ambassador_link(game_app, sessions):
    feed, transport, runtime = game_app
    identity = SimpleNamespace(user_id=42, first_name="<Sinov>", username=None)
    await runtime.word_games.guess(identity, "kitob")
    token = runtime.owner_tools.confirm(42)
    assert await runtime.owner_tools.erase(42, token)
    async with sessions() as session:
        assert (await session.get(Chat, -1)).added_by is None
        assert await session.scalar(select(func.count()).select_from(WordGame)) == 0


# ---------- league ----------


async def test_league_ranks_groups_hides_titles_without_consent_and_feeds_weekly(
    game_app, sessions
):
    feed, transport, runtime = game_app
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        session.add(Chat(id=-2, title="Boshqa sinf", is_active=True, bot_is_admin=True))
        session.add(Chat(id=-3, title="Nofaol", is_active=False, bot_is_admin=True))
        await session.flush()
        session.add(PointEvent(chat_id=-1, user_id=1, delta=5, reason="t", ref_id="a"))
        session.add(PointEvent(chat_id=-1, user_id=1, delta=-5, reason="t", ref_id="b"))
        session.add(PointEvent(chat_id=-2, user_id=1, delta=9, reason="t", ref_id="c"))
        session.add(PointEvent(chat_id=-3, user_id=1, delta=99, reason="t", ref_id="d"))
        old = now - timedelta(days=8)
        session.add(
            PointEvent(chat_id=-1, user_id=1, delta=50, reason="t", ref_id="e", created_at=old)
        )
    assert await runtime.league.standing(-1, now) == (2, 5, 2)
    await feed(command_update("/liga"))
    text = transport.methods[-1].text
    assert texts.LEAGUE_HIDDEN in text and "Boshqa sinf" not in text and "Nofaol" not in text
    assert "2-o’rin" in text
    await runtime.league.set_visible(-2, True)
    assert "Boshqa sinf" in await runtime.league.text(-1, "<Sinov>", now)
    data = {"top": [], "active": None, "done": 0, "missed": 0, "pending": 0, "league": (2, 2)}
    assert "/liga" in texts.weekly_summary(date(2026, 3, 15), data, "")


async def test_league_toggle_is_admin_only(game_app, sessions):
    from test_group_flows import callback

    feed, transport, runtime = game_app
    runtime.admins.get = AsyncMock(return_value=frozenset({42}))
    await feed(callback("lg:1", user=1))
    async with sessions() as session:
        assert not (await session.get(Chat, -1)).league_visible
    await feed(callback("lg:1", user=42))
    async with sessions() as session:
        assert (await session.get(Chat, -1)).league_visible


# ---------- achievements via the ledger ----------


async def test_new_achievements_unlock_from_real_award_paths(game_app, sessions):
    feed, transport, runtime = game_app
    assert await runtime.points.award(-1, 1, 3, "quiz", "game:1:q:0")
    for index in range(5):
        await runtime.points.award(-1, 1, 3, "krokodil", f"game:2:word:{index}")
    await runtime.points.award(-1, 1, 100, "test_bonus", "x")
    async with sessions() as session:
        keys = set(
            (await session.scalars(select(Achievement.key).where(Achievement.user_id == 1))).all()
        )
    assert {"first_quiz", "krok_host5", "points100"} <= keys
    rows = await runtime.achievements.list(-1, 1, reconcile=True)
    assert {"first_quiz", "krok_host5", "points100"} <= {row.key for row in rows}


# ---------- Kun so’zi ----------


async def test_word_game_flow_points_share_and_limits(game_app, sessions):
    feed, transport, runtime = game_app
    games = runtime.word_games
    answer = games.answer(today())
    wrong = next(candidate for candidate in word.WORDS if candidate != answer)
    identity = SimpleNamespace(user_id=1, first_name="<Sinov>", username=None)
    with pytest.raises(WordError):
        await games.guess(identity, "ab")
    state = await games.guess(identity, wrong)
    assert state["guesses"][0]["word"] == wrong and not state["finished"]
    assert state["answer"] is None
    state = await games.guess(identity, answer.upper())
    assert state["finished"] and state["solved"] and state["answer"] == answer
    again = await games.guess(identity, wrong)  # finished games ignore more guesses
    assert len(again["guesses"]) == 2
    async with sessions() as session:
        chat = await session.get(Chat, -1)
    before = len(transport.methods)
    result = await games.share(identity, chat)
    assert result["points"] == 10
    message = [m for m in transport.methods[before:] if isinstance(m, SendMessage)][-1]
    assert "2/6" in message.text and answer not in message.text.lower()
    with pytest.raises(WordError):
        await games.share(identity, chat)
    async with sessions() as session:
        event = (
            await session.scalars(select(PointEvent).where(PointEvent.reason == "word"))
        ).one()
        assert event.delta == 10 and event.chat_id == -1
        assert await session.get(Achievement, (-1, 1, "word_fast")) is not None


async def test_word_game_six_misses_finishes_without_points(game_app, sessions):
    feed, transport, runtime = game_app
    games = runtime.word_games
    answer = games.answer(today())
    wrong = [candidate for candidate in word.WORDS if candidate != answer][:6]
    identity = SimpleNamespace(user_id=2, first_name="Ali", username=None)
    for guess in wrong:
        state = await games.guess(identity, guess)
    assert state["finished"] and not state["solved"] and state["answer"] == answer
    async with sessions() as session:
        chat = await session.get(Chat, -1)
    assert (await games.share(identity, chat))["points"] == 0
    other = SimpleNamespace(user_id=3, first_name="Vali", username=None)
    with pytest.raises(WordError):
        await games.share(other, chat)  # nothing played yet


async def test_mini_app_word_endpoints_authenticate_and_verify_membership(
    game_app, sessions, settings
):
    _, transport, runtime = game_app
    bot = SimpleNamespace(
        get_chat_member=AsyncMock(return_value=SimpleNamespace(status="member")),
        send_message=AsyncMock(),
        save_prepared_keyboard_button=AsyncMock(return_value=SimpleNamespace(id="prep-1")),
    )
    runtime.word_games.bot = bot
    headers = {"X-Telegram-Init-Data": signed(auth_date=str(int(time.time())))}
    answer = runtime.word_games.answer(today())
    async with http(create_webapp_app(runtime, bot, settings)) as client:
        assert (await client.get("/webapp/api/word")).status == 401
        state = await (await client.get("/webapp/api/word", headers=headers)).json()
        assert state["guesses"] == [] and state["answer"] is None
        bad = await client.post("/webapp/api/word/guess", headers=headers, data="x")
        assert bad.status == 400
        invalid = await client.post("/webapp/api/word/guess", headers=headers, json={"guess": 5})
        assert invalid.status == 400
        assert (await invalid.json())["error"] == texts.WEB_COPY["word_invalid"]
        response = await client.post(
            "/webapp/api/word/guess", headers=headers, json={"guess": answer}
        )
        assert (await response.json())["solved"]
        bot.get_chat_member.return_value = SimpleNamespace(status="left")
        refused = await client.post("/webapp/api/word/share?chat_id=-1", headers=headers)
        assert refused.status == 403
        bot.get_chat_member.return_value = SimpleNamespace(status="member")
        shared = await client.post("/webapp/api/word/share?chat_id=-1", headers=headers)
        assert shared.status == 200 and (await shared.json())["points"] == 12
        prepared = await client.post("/webapp/api/add-button", headers=headers, json={})
        assert (await prepared.json())["id"] == "prep-1"
        call = bot.save_prepared_keyboard_button.await_args.kwargs
        assert call["user_id"] == 2 and call["button"].request_chat.bot_administrator_rights
        story = await (await client.get("/webapp/api/story", headers=headers)).json()
        assert "/webapp/card/2/" in story["url"] and "@OqibatBot" in story["text"]
        path = "/webapp" + story["url"].split("/webapp", 1)[1]
        card = await client.get(path)
        assert card.status == 200 and card.content_type == "image/png"
        assert (await card.read())[:8] == b"\x89PNG\r\n\x1a\n"
        assert (await client.get(path.replace("/2/", "/3/"))).status == 404
        labels = await (await client.get("/webapp/labels.js")).text()
        assert '"bot_username": "OqibatBot"' in labels
