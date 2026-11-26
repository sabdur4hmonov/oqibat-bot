"""Regenerate the six launch PNGs with Pillow and the bundled font."""

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bot import texts  # noqa: E402
from bot.config import Settings  # noqa: E402
from bot.services.cards import (  # noqa: E402
    ACCENT,
    BACKGROUND,
    PANEL,
    RANK_COLORS,
    draw_icon,
    fit_text,
    font,
)

INK, MUTED = "#f7f1e8", "#abc7cd"


def mark(draw, center, size):
    x, y = center
    radius = size / 2
    draw.rounded_rectangle(
        (x - radius, y - radius * 0.82, x + radius, y + radius * 0.63),
        radius=size // 5,
        fill=ACCENT,
    )
    draw.polygon(
        [
            (x - size * 0.29, y + size * 0.23),
            (x - size * 0.29, y + size * 0.51),
            (x + size * 0.015, y + size * 0.25),
        ],
        fill=ACCENT,
    )
    dot = size / 18
    for offset in (-size / 5, 0, size / 5):
        draw.ellipse((x + offset - dot, y - dot, x + offset + dot, y + dot), fill=BACKGROUND)


def profile(size):
    image = Image.new("RGB", (size, size), BACKGROUND)
    draw = ImageDraw.Draw(image)
    inset = size * 0.12
    draw.ellipse((inset, inset, size - inset, size - inset), fill=PANEL)
    mark(draw, (size // 2, size // 2), round(size * 0.53))
    return image


def base(height, name, instagram):
    image = Image.new("RGB", (1080, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.ellipse((690, -200, 1330, 440), fill="#113b43")
    draw.ellipse((-330, height - 280, 440, height + 480), fill="#102e3d")
    draw.rounded_rectangle((44, 44, 1036, height - 44), radius=42, outline="#294652", width=2)
    mark(draw, (113, 121), 54)
    draw.text((162, 121), fit_text(name, font(30), 790), font=font(30), fill=ACCENT, anchor="lm")
    draw.line((90, height - 165, 990, height - 165), fill="#294652", width=2)
    handle = fit_text("@" + instagram, font(35), 880)
    draw.text((92, height - 117), handle, font=font(35), fill=ACCENT)
    return image, draw


def title(draw, lines, *, top=226, size=82):
    for index, line in enumerate(lines):
        draw.text((88, top + index * (size + 10)), line, font=font(size), fill=INK, anchor="lt")


def add_post(name, username, instagram):
    image, draw = base(1350, name, instagram)
    title(draw, texts.BRAND_ADD_TITLE)
    for index, step in enumerate(texts.BRAND_ADD_STEPS, 1):
        y = 431 + (index - 1) * 166
        draw.rounded_rectangle((88, y, 992, y + 139), radius=23, fill=PANEL)
        draw.ellipse((112, y + 43, 164, y + 95), fill=ACCENT)
        draw.text((138, y + 69), str(index), font=font(28), fill=BACKGROUND, anchor="mm")
        copy = fit_text(step.format(username=username), font(30), 770)
        draw.text((186, y + 69), copy, font=font(30), fill=INK, anchor="lm")
    return image


def games_post(name, instagram):
    image, draw = base(1350, name, instagram)
    title(draw, texts.BRAND_GAMES_TITLE)
    for index, (kind, (_, game, color)) in enumerate(texts.GAME_STYLE.items()):
        x, y = 88 + index % 2 * 462, 431 + index // 2 * 99
        draw.rounded_rectangle((x, y, x + 442, y + 82), radius=21, fill=PANEL)
        draw_icon(draw, kind, x + 15, y + 20, 42, color)
        draw.text(
            (x + 70, y + 41),
            fit_text(game, font(27), 355),
            font=font(27),
            fill=INK,
            anchor="lm",
        )
    return image


def weekly_post(name, instagram):
    image, draw = base(1350, name, instagram)
    title(draw, texts.BRAND_WEEKLY_TITLE)
    draw.text((90, 418), texts.BRAND_WEEKLY_SAMPLE, font=font(31), fill=MUTED)
    podium = zip(texts.CARD_PREVIEW_NAMES[:3], RANK_COLORS, strict=True)
    for index, (example, color) in enumerate(podium):
        y = 503 + index * 187
        draw.rounded_rectangle((88, y, 992, y + 153), radius=23, fill=PANEL)
        draw.ellipse((116, y + 42, 184, y + 110), fill=color)
        draw.text((150, y + 76), str(index + 1), font=font(33), fill=BACKGROUND, anchor="mm")
        draw.text((220, y + 76), example, font=font(38), fill=INK, anchor="lm")
        score = texts.card_points(150 - index * 23)
        draw.text((958, y + 76), score, font=font(37), fill=color, anchor="rm")
    return image


def story(name, username, instagram):
    image, draw = base(1920, name, instagram)
    title(draw, texts.BRAND_STORY_TITLE, top=296, size=96)
    draw.text((90, 554), texts.BRAND_STORY_LINE, font=font(37), fill=MUTED)
    mark(draw, (540, 1000), 500)
    draw.text(
        (540, 1420), fit_text("@" + username, font(56), 900), font=font(56), fill=INK, anchor="mm"
    )
    draw.text((540, 1525), texts.SLOGAN, font=font(38), fill=ACCENT, anchor="mm")
    return image


def generate(directory, name, username, instagram):
    directory.mkdir(parents=True, exist_ok=True)
    for filename, image in (
        ("bot-avatar.png", profile(640)),
        ("instagram-profile.png", profile(1080)),
        ("instagram-add.png", add_post(name, username, instagram)),
        ("instagram-games.png", games_post(name, instagram)),
        ("instagram-weekly.png", weekly_post(name, instagram)),
        ("instagram-story.png", story(name, username, instagram)),
    ):
        image.save(directory / filename, optimize=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/brand")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.example")
    args = parser.parse_args()
    settings = Settings(_env_file=args.env_file)
    generate(
        args.output,
        settings.bot_name or texts.CARD_BRAND,
        settings.bot_username,
        settings.instagram_handle,
    )


if __name__ == "__main__":
    main()
