"""Regenerate the logo assets in docs/ from docs/source/logo.jpeg.

Run from the project root:  python tools/make_logo.py

The source logo is a blue paper-plane/broom mark plus a white wordmark, on a
solid near-black background. This script keys that background out into a real
alpha channel, un-mattes the edge pixels so no dark or grey fringe survives,
and writes:

    docs/logo.png         full logo, transparent       (dark backgrounds, docs)
    docs/logo-icon.png    icon only, transparent       (README header, favicon)
    docs/logo-avatar.png  icon on the dark background  (repo avatar, social preview)

The white wordmark needs a dark backdrop, which is why logo-avatar.png exists.

How the matte is built: every pixel is projected onto the line between the
background colour and the nearest known-foreground colour. That gives the
coverage fraction (alpha) directly, and the same projection inverted recovers the
original foreground colour, so semi-transparent edge pixels stay the right hue
instead of turning grey.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "source" / "logo.jpeg"
OUT = ROOT / "docs"

CORE_DISTANCE = 55.0  # colour distance that is certainly foreground
BG_NOISE = 12.0  # colour distance below which a pixel is certainly background


def load_source() -> np.ndarray:
    return np.asarray(Image.open(SRC).convert("RGB")).astype(np.float32)


def background_colour(pixels: np.ndarray) -> np.ndarray:
    """Median of a thin border ring - robust to a stray pixel or two."""
    ring = np.concatenate(
        [
            pixels[:24, :].reshape(-1, 3),
            pixels[-24:, :].reshape(-1, 3),
            pixels[:, :24].reshape(-1, 3),
            pixels[:, -24:].reshape(-1, 3),
        ]
    )
    return np.median(ring, axis=0)


def build_matte(pixels: np.ndarray, bg: np.ndarray) -> np.ndarray:
    distance = np.sqrt(((pixels - bg) ** 2).sum(axis=2))
    core = distance > CORE_DISTANCE

    # nearest confident-foreground colour for every pixel
    _, (rows, cols) = ndimage.distance_transform_edt(~core, return_indices=True)
    nearest = pixels[rows, cols]

    # project P-bg onto F-bg: alpha is how far along the background->foreground line
    to_fg = nearest - bg
    to_px = pixels - bg
    denominator = np.maximum((to_fg * to_fg).sum(axis=2), 1.0)
    alpha = (to_px * to_fg).sum(axis=2) / denominator
    alpha = np.clip(alpha, 0.0, 1.0)
    alpha[core] = 1.0
    alpha[distance < BG_NOISE] = 0.0

    # sub-pixel smoothing only: kills JPEG noise, keeps the shape
    smooth = np.asarray(
        Image.fromarray((alpha * 255).astype(np.uint8), mode="L").filter(
            ImageFilter.GaussianBlur(0.7)
        )
    ).astype(np.float32) / 255.0
    smooth[alpha > 0.97] = 1.0
    smooth[smooth < 0.03] = 0.0
    return smooth


def unmatt(pixels: np.ndarray, alpha: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """P = a*F + (1-a)*bg  ->  F = bg + (P-bg)/a."""
    a = np.maximum(alpha, 0.01)[..., None]
    colour = np.clip(bg + (pixels - bg) / a, 0, 255)
    return np.where(alpha[..., None] > 0.01, colour, pixels)


def to_rgba(pixels: np.ndarray, alpha: np.ndarray) -> Image.Image:
    rgba = np.dstack([pixels, alpha * 255.0]).round().astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def content_box(alpha: np.ndarray, margin: int = 2) -> tuple[int, int, int, int]:
    rows = np.where((alpha > 0.08).any(axis=1))[0]
    cols = np.where((alpha > 0.08).any(axis=0))[0]
    return (
        int(cols.min()) - margin,
        int(rows.min()) - margin,
        int(cols.max()) + 1 + margin,
        int(rows.max()) + 1 + margin,
    )


def split_icon(alpha: np.ndarray, box: tuple[int, int, int, int]) -> int:
    """Row index that separates the icon from the wordmark (largest empty band)."""
    left, top, right, bottom = box
    occupied = (alpha[top:bottom, left:right] > 0.08).any(axis=1)
    best_gap, best_start, start = 0, top, None
    for offset, has_content in enumerate(occupied):
        if not has_content and start is None:
            start = offset
        elif has_content and start is not None:
            if offset - start > best_gap:
                best_gap, best_start = offset - start, top + start
            start = None
    if start is not None and len(occupied) - start > best_gap:
        best_start = top + start
    return best_start


def square(image: Image.Image, size: int, fill: float) -> Image.Image:
    """Centre `image` on a transparent square so its longest side is `fill` of it."""
    side = int(max(image.size) / fill)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas.resize((size, size), Image.LANCZOS)


def main() -> None:
    pixels = load_source()
    bg = background_colour(pixels)
    alpha = build_matte(pixels, bg)
    rgba = to_rgba(unmatt(pixels, alpha, bg), alpha)

    box = content_box(alpha)
    full = rgba.crop(box)

    gap = split_icon(alpha, box)
    icon_region = rgba.crop((box[0], box[1], box[2], gap))
    icon_alpha = alpha[box[1] : gap, box[0] : box[2]]
    icon = icon_region.crop(content_box(icon_alpha))

    square(full, 1024, fill=0.92).save(OUT / "logo.png", optimize=True)
    square(icon, 512, fill=0.94).save(OUT / "logo-icon.png", optimize=True)

    avatar = Image.new("RGBA", (1024, 1024), (13, 17, 23, 255))  # #0D1117
    badge = square(icon, 1024, fill=0.72)
    avatar.paste(badge, (0, 0), badge)
    avatar.convert("RGB").save(OUT / "logo-avatar.png", optimize=True)

    print(f"background   {bg.astype(int).tolist()}")
    print(f"content box  {box}")
    print(f"icon split   y={gap}  icon size {icon.size}")
    print(f"transparent  {float((alpha < 0.03).mean() * 100):.1f}% of the source")
    for name in ("logo.png", "logo-icon.png", "logo-avatar.png"):
        path = OUT / name
        print(f"wrote {path.relative_to(ROOT)}  {path.stat().st_size // 1024} KiB")


if __name__ == "__main__":
    sys.exit(main())
