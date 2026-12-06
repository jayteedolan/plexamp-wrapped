"""Anti-aliased drawing primitives built on Pillow."""

from __future__ import annotations

import hashlib
import random
from typing import Optional, Sequence, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import fonts
from .themes import RGB, Page

SS = 4  # supersampling factor for shapes


def vertical_gradient(size: Tuple[int, int], top: RGB, bottom: RGB) -> Image.Image:
    mask = Image.linear_gradient("L").resize(size, Image.BILINEAR)
    return Image.composite(Image.new("RGB", size, bottom), Image.new("RGB", size, top), mask).convert("RGBA")


def glow(img: Image.Image, center: Tuple[int, int], radius: int, color: RGB, alpha: float) -> None:
    """Soft radial glow composited in place."""
    d = radius * 2
    # radial_gradient hits 255 only in the corners; the inscribed circle edge is ~180.
    mask = Image.radial_gradient("L").resize((d, d), Image.BICUBIC)
    mask = mask.point(lambda v: int(255 * alpha * max(0.0, 1 - v / 180.0) ** 2))
    layer = Image.new("RGBA", (d, d), color + (0,))
    layer.putalpha(mask)
    paste_clipped(img, layer, (int(center[0] - radius), int(center[1] - radius)))


def paste_clipped(
    img: Image.Image, layer: Image.Image, pos: Tuple[int, int], fade: Optional[Tuple[int, int]] = None
) -> None:
    """Alpha-composite ``layer`` at ``pos`` (may hang off the canvas).

    ``fade=(y0, y1)`` makes the layer fully visible above y0 and invisible below y1.
    """
    tmp = Image.new("RGBA", img.size, (0, 0, 0, 0))
    tmp.paste(layer, pos)
    if fade:
        w, h = img.size
        y0, y1 = fade
        ramp = Image.new("L", (w, h), 0)
        ramp.paste(255, (0, 0, w, y0))
        ramp.paste(ImageOps.invert(Image.linear_gradient("L")).resize((w, y1 - y0), Image.BILINEAR), (0, y0))
        tmp.putalpha(ImageChops.multiply(tmp.getchannel("A"), ramp))
    img.alpha_composite(tmp)


def rr_mask(size: Tuple[int, int], radius: float) -> Image.Image:
    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=radius * SS, fill=255)
    return big.resize((w, h), Image.LANCZOS)


def ellipse_mask(size: Tuple[int, int]) -> Image.Image:
    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(big).ellipse((0, 0, w * SS - 1, h * SS - 1), fill=255)
    return big.resize((w, h), Image.LANCZOS)


def fill_rrect(img: Image.Image, box: Sequence[float], radius: float, fill: Tuple[int, ...]) -> None:
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return
    mask = rr_mask((w, h), min(radius, w / 2, h / 2))
    if len(fill) == 4 and fill[3] < 255:
        mask = mask.point(lambda v: v * fill[3] // 255)
    img.paste(Image.new("RGB", (w, h), fill[:3]), (x0, y0), mask)


def shadow(
    img: Image.Image, box: Sequence[float], radius: float, blur: int = 28, dy: int = 18, alpha: int = 110
) -> None:
    x0, y0, x1, y1 = (int(v) for v in box)
    pad = blur * 3
    w, h = x1 - x0, y1 - y0
    layer = Image.new("L", (w + pad * 2, h + pad * 2), 0)
    layer.paste(rr_mask((w, h), radius).point(lambda v: v * alpha // 255), (pad, pad))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    black = Image.new("RGB", layer.size, (0, 0, 0))
    img.paste(black, (x0 - pad, y0 - pad + dy), layer)


def cover_crop(src: Image.Image, size: Tuple[int, int]) -> Image.Image:
    return ImageOps.fit(src, size, Image.LANCZOS, centering=(0.5, 0.5))


def paste_art(
    img: Image.Image,
    art: Optional[Image.Image],
    box: Sequence[int],
    radius: float,
    *,
    label: str = "",
    circle: bool = False,
    drop_shadow: bool = True,
) -> None:
    x0, y0, x1, y1 = (int(v) for v in box)
    size = (x1 - x0, y1 - y0)
    if art is None:
        art = placeholder(label, size, circle)
    tile = cover_crop(art.convert("RGB"), size)
    mask = ellipse_mask(size) if circle else rr_mask(size, radius)
    if drop_shadow:
        if circle:
            _circle_shadow(img, box)
        else:
            shadow(img, box, radius, blur=max(10, size[0] // 22), dy=max(6, size[0] // 30), alpha=90)
    img.paste(tile, (x0, y0), mask)


def _circle_shadow(img: Image.Image, box: Sequence[int]) -> None:
    x0, y0, x1, y1 = (int(v) for v in box)
    blur = max(10, (x1 - x0) // 22)
    pad = blur * 3
    w, h = x1 - x0, y1 - y0
    layer = Image.new("L", (w + pad * 2, h + pad * 2), 0)
    layer.paste(ellipse_mask((w, h)).point(lambda v: v * 90 // 255), (pad, pad))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste(Image.new("RGB", layer.size, (0, 0, 0)), (x0 - pad, y0 - pad + blur // 2), layer)


def placeholder(label: str, size: Tuple[int, int], circle: bool = False) -> Image.Image:
    """Deterministic gradient 'cover' used when no artwork is available."""
    h = hashlib.sha1((label or "?").encode("utf-8")).digest()
    hue1, hue2 = h[0] / 255, (h[0] / 255 + 0.12 + h[1] / 255 * 0.25) % 1.0
    c1, c2 = _hsv(hue1, 0.65, 0.95), _hsv(hue2, 0.75, 0.55)
    w, hgt = size
    base = vertical_gradient(size, c1, c2).convert("RGB")
    d = ImageDraw.Draw(base, "RGBA")
    rnd = random.Random(h)
    for _ in range(3):
        r = rnd.randint(int(w * 0.25), int(w * 0.6))
        cx, cy = rnd.randint(0, w), rnd.randint(0, hgt)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 22))
    initials = "".join(wd[0] for wd in (label or "?").replace("-", " ").split()[:2]).upper() or "?"
    fsize = int(min(w, hgt) * 0.42)
    fonts.draw_text(
        d, (w / 2, hgt / 2 + fsize * 0.36), initials, "extrabold", fsize, (255, 255, 255, 235), "m"
    )
    return base


def _hsv(h: float, s: float, v: float) -> RGB:
    import colorsys

    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


def background(size: Tuple[int, int], page: Page, seed: int = 0) -> Image.Image:
    """Page gradient with a few soft accent glows, deterministic per ``seed``."""
    img = vertical_gradient(size, page.top, page.bottom)
    rnd = random.Random(seed)
    w, h = size
    glow(
        img,
        (int(w * rnd.uniform(0.7, 1.05)), int(h * rnd.uniform(0.0, 0.12))),
        int(w * 0.85),
        page.accent,
        0.30,
    )
    glow(
        img,
        (int(w * rnd.uniform(-0.05, 0.25)), int(h * rnd.uniform(0.82, 1.0))),
        int(w * 0.8),
        page.accent,
        0.20,
    )
    # a few large, faint rings for texture (own layer: drawing translucent colours
    # straight onto an RGBA image would overwrite pixels rather than blend them)
    rings = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(rings)
    for _ in range(3):
        r = rnd.randint(int(w * 0.35), int(w * 0.8))
        cx, cy = rnd.randint(0, w), rnd.randint(0, h)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=page.fg + (14,), width=3)
    img.alpha_composite(rings)
    return img


def pill(img: Image.Image, xy: Tuple[int, int], text: str, page: Page, size: int = 28) -> int:
    """Rounded label with accent fill; returns its right edge."""
    x, y = xy
    pad_x, pad_y = 26, 14
    tw = fonts.text_width(text, "bold", size)
    box = (x, y, x + tw + pad_x * 2, y + size + pad_y * 2 + 4)
    fill_rrect(img, box, (box[3] - box[1]) / 2, page.accent + (255,))
    d = ImageDraw.Draw(img)
    fonts.draw_text(d, (x + pad_x, y + pad_y + size * 0.95), text, "bold", size, page.on_accent)
    return int(box[2])
