"""Draw the helper's icons (and the store's small promo tile) with Pillow.

Run from the repo root:

    uv run --with pillow python extension/tools/make_icons.py

Writes extension/icons/icon-{16,32,48,128}.png (used by the extension), plus
extension/store/logo-300.png (Edge Add-ons store logo) and promo-small-440x280.png (the
stores' small promo tile). The art is our own: the
site's gold four-point star on a dark rounded square. No HoYoverse logos or game art.
Everything is drawn larger and scaled down (supersampling), so edges stay smooth.
"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

EXTENSION = Path(__file__).resolve().parent.parent
ICONS = EXTENSION / "icons"
STORE = EXTENSION / "store"

SS = 8  # supersampling factor

INK = (10, 12, 20)  # #0a0c14
SURFACE = (24, 28, 41)  # #181c29
STAR_LIGHT = (246, 231, 195)  # #f6e7c3
STAR_DEEP = (194, 159, 93)  # #c29f5d
GOLD = (243, 213, 143)  # #f3d58f
TEXT = (201, 206, 222)  # #c9cede
MUTED = (127, 135, 158)  # #7f879e

# The site logo: viewBox 0 0 32 32, star from 2 to 30, centre hole r = 3.2.
STAR = [
    (16, 2),
    (19.5, 12.5),
    (30, 16),
    (19.5, 19.5),
    (16, 30),
    (12.5, 19.5),
    (2, 16),
    (12.5, 12.5),
]
HOLE = 3.2


def diagonal_gradient(size: int, start, end) -> Image.Image:
    """Top-left → bottom-right gradient, like the SVG's x1=0 y1=0 x2=1 y2=1."""
    down = Image.linear_gradient("L")  # 256 x 256, black at the top → white at the bottom
    across = down.transpose(Image.Transpose.TRANSPOSE)  # black on the left → white on the right
    mix = ImageChops.add(down, across, scale=2).resize((size, size), Image.Resampling.BILINEAR)
    return Image.composite(
        Image.new("RGB", (size, size), end), Image.new("RGB", (size, size), start), mix
    )


def vertical_gradient(width: int, height: int, top, bottom) -> Image.Image:
    ramp = Image.linear_gradient("L").resize((width, height))
    return Image.composite(
        Image.new("RGB", (width, height), bottom), Image.new("RGB", (width, height), top), ramp
    )


def star_layer(
    canvas: int, box: tuple[float, float, float], hole_color, glow: float
) -> Image.Image:
    """An RGBA layer with the star drawn at (x, y, size) in canvas pixels."""
    x0, y0, size = box
    scale = size / 28.0  # the star spans 28 units (2 → 30)

    def pt(p):
        return (x0 + (p[0] - 2) * scale, y0 + (p[1] - 2) * scale)

    mask = Image.new("L", (canvas, canvas), 0)
    ImageDraw.Draw(mask).polygon([pt(p) for p in STAR], fill=255)
    layer = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))

    if glow > 0:
        halo = mask.filter(ImageFilter.GaussianBlur(size * 0.12))
        halo = halo.point(lambda v: int(v * glow))
        layer.paste(Image.new("RGBA", (canvas, canvas), GOLD + (255,)), (0, 0), halo)

    fill = Image.new("RGB", (canvas, canvas), STAR_DEEP)
    grad = diagonal_gradient(int(size) + 2, STAR_LIGHT, STAR_DEEP)
    fill.paste(grad, (int(x0), int(y0)))
    layer.paste(fill.convert("RGBA"), (0, 0), mask)

    cx, cy = pt((16, 16))
    r = HOLE * scale
    ImageDraw.Draw(layer).ellipse((cx - r, cy - r, cx + r, cy + r), fill=hole_color + (255,))
    return layer


def icon(px: int) -> Image.Image:
    canvas = px * SS
    # Chrome suggests transparent padding on the large icon; small ones use the full square.
    inset = {16: 0, 32: 0.5, 48: 2, 128: 10, 300: 18}.get(px, 0) * SS
    side = canvas - 2 * inset
    radius = side * 0.24

    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    tile = vertical_gradient(canvas, canvas, SURFACE, INK).convert("RGBA")
    tile_mask = Image.new("L", (canvas, canvas), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle(
        (inset, inset, canvas - inset - 1, canvas - inset - 1), radius=radius, fill=255
    )
    img.paste(tile, (0, 0), tile_mask)

    if px >= 48:  # a thin gold rim reads well large, but muddies the tiny sizes
        rim = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
        ImageDraw.Draw(rim).rounded_rectangle(
            (inset, inset, canvas - inset - 1, canvas - inset - 1),
            radius=radius,
            outline=GOLD + (60,),
            width=max(SS, int(canvas * 0.012)),
        )
        img = Image.alpha_composite(img, rim)

    star_share = 0.86 if px <= 32 else 0.78  # the star fills more of the tiny icons
    size = side * star_share
    offset = (canvas - size) / 2
    glow = 0.0 if px <= 32 else 0.45
    img = Image.alpha_composite(img, star_layer(canvas, (offset, offset, size), INK, glow))
    return img.resize((px, px), Image.Resampling.LANCZOS)


def font(names: list[str], size: int) -> ImageFont.ImageFont:
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def night_sky(W: int, H: int, stars: int) -> Image.Image:
    """The site's dark backdrop with a quiet starfield, the same every run."""
    img = vertical_gradient(W, H, (18, 21, 31), INK).convert("RGBA")
    rng = random.Random(7)
    dots = ImageDraw.Draw(img)
    for _ in range(stars):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.choice((1.0, 1.4, 2.0))
        a = rng.randint(40, 140)
        dots.ellipse((x - r, y - r, x + r, y + r), fill=(230, 232, 245, a))
    return img


def promo_small() -> Image.Image:
    w, h = 440, 280
    W, H = w * 2, h * 2  # 2x is plenty for text and the star
    img = night_sky(W, H, 90)

    star_size = 230
    img = Image.alpha_composite(img, star_layer_full(W, H, (70, (H - star_size) / 2, star_size)))

    draw = ImageDraw.Draw(img)
    title = font(["georgiab.ttf", "Georgia Bold.ttf", "DejaVuSerif-Bold.ttf"], 50)
    body = font(["segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"], 27)
    x = 345
    draw.text((x, 170), "Paimon's Planner", font=title, fill=GOLD)
    draw.text((x, 232), "helper", font=title, fill=STAR_LIGHT)
    draw.text((x, 318), "Link your HoYoLAB login", font=body, fill=TEXT)
    draw.text((x, 354), "in one click. Read-only.", font=body, fill=MUTED)
    return img.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)


def star_layer_full(w: int, h: int, box: tuple[float, float, float]) -> Image.Image:
    """star_layer for a non-square canvas."""
    side = max(w, h)
    layer = star_layer(side, box, INK, 0.5)
    return layer.crop((0, 0, w, h))


def main() -> None:
    ICONS.mkdir(exist_ok=True)
    for px in (16, 32, 48, 128):
        path = ICONS / f"icon-{px}.png"
        icon(px).save(path, optimize=True)
        print(f"wrote {path.relative_to(EXTENSION.parent)}")
    STORE.mkdir(exist_ok=True)
    for name, image in (("logo-300.png", icon(300)), ("promo-small-440x280.png", promo_small())):
        path = STORE / name
        image.save(path, optimize=True)
        print(f"wrote {path.relative_to(EXTENSION.parent)}")


if __name__ == "__main__":
    main()
