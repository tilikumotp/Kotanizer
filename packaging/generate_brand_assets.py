"""Generate the README brand assets: hero banners (dark/light) and a logo mark.

The geometry mirrors ``generate_icon.py`` so the README banner, the Windows icon
and the in-app logo share one visual identity. Everything is drawn
programmatically; no artwork is fetched from third parties.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_icon import create_kotanizer_icon  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "screenshots"

WIDTH, HEIGHT = 1200, 360
FONT_DIR = Path("C:/Windows/Fonts")

THEMES = {
    "dark": {
        "bg": (11, 15, 25),
        "grid": (148, 163, 184, 6),
        "title": (241, 245, 249),
        "muted": (148, 163, 184),
        "pill_border": (51, 65, 85),
        "pill_text": (203, 213, 225),
    },
    "light": {
        "bg": (248, 250, 252),
        "grid": (15, 23, 42, 7),
        "title": (15, 23, 42),
        "muted": (100, 116, 139),
        "pill_border": (203, 213, 225),
        "pill_text": (51, 65, 85),
    },
}


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def text_width(text: str, font: ImageFont.FreeTypeFont) -> float:
    left, _, right, _ = font.getbbox(text)
    return right - left


def draw_grid(canvas: Image.Image, color: tuple[int, ...], step: int = 60) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for x in range(step, WIDTH, step):
        draw.line([(x, 0), (x, HEIGHT)], fill=color, width=1)
    for y in range(step, HEIGHT, step):
        draw.line([(0, y), (WIDTH, y)], fill=color, width=1)
    canvas.alpha_composite(overlay)


def draw_pills(
    draw: ImageDraw.ImageDraw,
    labels: list[str],
    font: ImageFont.FreeTypeFont,
    top: int,
    border: tuple[int, ...],
    text_color: tuple[int, ...],
    canvas_width: int = WIDTH,
) -> None:
    height = 34
    padding = 16
    gap = 12
    widths = [text_width(label, font) + padding * 2 for label in labels]
    total = sum(widths) + gap * (len(labels) - 1)
    x = (canvas_width - total) / 2
    for label, width in zip(labels, widths, strict=True):
        draw.rounded_rectangle(
            [x, top, x + width, top + height],
            radius=height / 2,
            outline=border,
            width=1,
        )
        draw.text((x + width / 2, top + height / 2 + 1), label, font=font, fill=text_color, anchor="mm")
        x += width + gap


def build_hero(theme: str) -> Image.Image:
    palette = THEMES[theme]
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), palette["bg"])
    draw = ImageDraw.Draw(canvas)
    draw_grid(canvas, palette["grid"])

    icon_size = 92
    icon = create_kotanizer_icon(icon_size)
    icon_x = (WIDTH - icon_size) // 2
    canvas.alpha_composite(icon, (icon_x, 54))

    title_font = load_font("seguisb.ttf", 56)
    tagline_font = load_font("segoeui.ttf", 20)
    pill_font = load_font("seguisb.ttf", 14)

    draw.text((WIDTH / 2, 160), "Kotanizer", font=title_font, fill=palette["title"], anchor="mt")
    draw.text(
        (WIDTH / 2, 238),
        "Local-first document organizer, converter and study-book compiler",
        font=tagline_font,
        fill=palette["muted"],
        anchor="mt",
    )
    draw_pills(
        draw,
        ["Windows 10 / 11", "Runs offline", "MIT licensed"],
        pill_font,
        282,
        palette["pill_border"],
        palette["pill_text"],
    )
    return canvas


def build_logo() -> Image.Image:
    return create_kotanizer_icon(512)


def build_social() -> Image.Image:
    """1280x640 card for Settings -> Social preview (GitHub renders it at 2:1)."""
    palette = THEMES["dark"]
    width, height = 1280, 640
    canvas = Image.new("RGBA", (width, height), palette["bg"])
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    grid = ImageDraw.Draw(overlay)
    for x in range(80, width, 80):
        grid.line([(x, 0), (x, height)], fill=palette["grid"], width=1)
    for y in range(80, height, 80):
        grid.line([(0, y), (width, y)], fill=palette["grid"], width=1)
    canvas.alpha_composite(overlay)

    draw = ImageDraw.Draw(canvas)
    icon_size = 120
    canvas.alpha_composite(create_kotanizer_icon(icon_size), ((width - icon_size) // 2, 132))

    title_font = load_font("seguisb.ttf", 76)
    tagline_font = load_font("segoeui.ttf", 26)
    pill_font = load_font("seguisb.ttf", 17)

    draw.text((width / 2, 286), "Kotanizer", font=title_font, fill=palette["title"], anchor="mt")
    draw.text(
        (width / 2, 396),
        "Local-first document organizer, converter and study-book compiler",
        font=tagline_font,
        fill=palette["muted"],
        anchor="mt",
    )

    draw_pills(
        draw,
        ["Windows 10 / 11", "Runs offline", "MIT licensed"],
        pill_font,
        454,
        palette["pill_border"],
        palette["pill_text"],
        canvas_width=width,
    )
    return canvas


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        path = OUT_DIR / f"hero-{theme}.png"
        build_hero(theme).save(path, optimize=True)
        print(f"Wrote {path}")
    social_path = OUT_DIR / "social-preview.png"
    build_social().save(social_path, optimize=True)
    print(f"Wrote {social_path}")
    logo_path = OUT_DIR / "logo.png"
    build_logo().save(logo_path, optimize=True)
    print(f"Wrote {logo_path}")


if __name__ == "__main__":
    main()
