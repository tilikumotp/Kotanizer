"""Generate a sleek, modern multi-resolution Windows .ico file for Kotanizer."""

from pathlib import Path
from PIL import Image, ImageDraw


def create_kotanizer_icon(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = size / 256.0

    # 1. Base Squircle / Rounded Rectangle
    margin = int(12 * s)
    radius = int(54 * s)
    box = [margin, margin, size - margin, size - margin]
    # Deep midnight obsidian fill with glowing cyan-indigo border
    draw.rounded_rectangle(box, radius=radius, fill=(11, 15, 25, 255), outline=(99, 102, 241, 230), width=max(1, int(4 * s)))

    # Subtle inner gradient glow ring
    inner_margin = margin + max(1, int(3 * s))
    inner_box = [inner_margin, inner_margin, size - inner_margin, size - inner_margin]
    draw.rounded_rectangle(inner_box, radius=max(1, radius - int(3 * s)), outline=(56, 189, 248, 120), width=max(1, int(2 * s)))

    # 2. Kotanizer "K" Monogram Anatomy:
    # A) Vertical Stem (Document Pillar)
    stem_x1 = int(62 * s)
    stem_x2 = int(98 * s)
    stem_y1 = int(56 * s)
    stem_y2 = int(200 * s)
    stem_radius = int(12 * s)
    draw.rounded_rectangle([stem_x1, stem_y1, stem_x2, stem_y2], radius=stem_radius, fill=(241, 245, 249, 255))
    # Document spine accent notch
    notch_y1 = int(94 * s)
    notch_y2 = int(162 * s)
    draw.rounded_rectangle([stem_x1 + int(6 * s), notch_y1, stem_x2 - int(6 * s), notch_y2], radius=int(6 * s), fill=(203, 213, 225, 255))

    # B) Upper Diagonal Wing (Ascending Cyan Blade / Fold)
    wing_up = [
        (int(106 * s), int(136 * s)),
        (int(168 * s), int(64 * s)),
        (int(196 * s), int(64 * s)),
        (int(196 * s), int(90 * s)),
        (int(132 * s), int(158 * s)),
    ]
    draw.polygon(wing_up, fill=(56, 189, 248, 255))
    # Highlight tip
    draw.ellipse([int(186 * s), int(60 * s), int(202 * s), int(76 * s)], fill=(125, 211, 252, 255))

    # C) Lower Diagonal Wing (Descending Indigo-Violet Foundation)
    wing_down = [
        (int(124 * s), int(144 * s)),
        (int(196 * s), int(198 * s)),
        (int(166 * s), int(198 * s)),
        (int(104 * s), int(158 * s)),
    ]
    draw.polygon(wing_down, fill=(129, 140, 248, 255))

    # D) Center Sparkle / Neural Core Node
    cx = int(114 * s)
    cy = int(144 * s)
    core_r = int(10 * s)
    draw.ellipse([cx - core_r, cy - core_r, cx + core_r, cy + core_r], fill=(255, 255, 255, 255), outline=(99, 102, 241, 255), width=max(1, int(2 * s)))

    # Outer Ambient Pulse dot (top right)
    dot_cx = int(212 * s)
    dot_cy = int(44 * s)
    dot_r = int(7 * s)
    draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=(56, 189, 248, 240), outline=(255, 255, 255, 200), width=max(1, int(2 * s)))

    return img


def main():
    assets_dir = Path(r"T:\Kotanizer\kotanizer\packaging\assets")
    assets_dir.mkdir(parents=True, exist_ok=True)
    icon_path = assets_dir / "app_icon.ico"

    sizes = [256, 128, 64, 48, 32, 16]
    images = [create_kotanizer_icon(s) for s in sizes]
    images[0].save(icon_path, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[1:])
    print(f"Kotanizer icon generated at {icon_path} with sizes: {sizes}")


if __name__ == "__main__":
    main()
