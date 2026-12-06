"""The individual 'Wrapped' story cards (1080x1920 PNGs)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from PIL import Image, ImageDraw

from ..artwork import CachedArtwork
from ..stats import Ranked, Wrapped, norm
from . import draw as dr
from . import fonts as F
from .themes import Page

W, H, M = 1080, 1920, 84
CONTENT_W = W - 2 * M
ART_SIZE = 640  # one fetch size per image keeps the cache small


@dataclass
class Ctx:
    w: Wrapped
    pages: List[Page]
    artwork: Optional[CachedArtwork] = None

    def art(self, ref: Optional[str], size: int = ART_SIZE) -> Optional[Image.Image]:
        return self.artwork.get(ref, size) if (self.artwork and ref) else None

    def page(self, i: int) -> Page:
        return self.pages[i % len(self.pages)]

    @property
    def label(self) -> str:
        return short_label(self.w)


def short_label(w: Wrapped) -> str:
    if w.label.isdigit():
        return w.label
    s, e = w.start, w.end
    if s.year == e.year:
        return f"{calendar.month_abbr[s.month]} {s.day} – {calendar.month_abbr[e.month]} {e.day}, {s.year}"
    return (
        f"{calendar.month_abbr[s.month]} {s.day}, {s.year} – {calendar.month_abbr[e.month]} {e.day}, {e.year}"
    )


# ----------------------------------------------------------------------------- chrome


def _new(ctx: Ctx, idx: int) -> Tuple[Image.Image, ImageDraw.ImageDraw, Page]:
    page = ctx.page(idx)
    img = dr.background((W, H), page, seed=idx * 7919 + 13)
    return img, ImageDraw.Draw(img), page


def _spaced(d, x: float, y: float, text: str, weight: str, size: int, fill, spacing: float = 4.0) -> float:
    for ch in text:
        x += F.draw_text(d, (x, y), ch, weight, size, fill) + spacing
    return x


def eyebrow(d, page: Page, text: str, y: int = 168) -> None:
    text = text.upper()
    d.rounded_rectangle((M, y - 28, M + 54, y - 22), radius=3, fill=page.accent)
    _spaced(d, M + 76, y, text, "bold", 28, page.accent, 5)


def headline(d, page: Page, lines: List[str], y: int, size: int = 92, weight: str = "extrabold") -> int:
    """Left-aligned headline; returns the baseline of the next free line."""
    for line in lines:
        s = F.fit_size(line, weight, size, CONTENT_W, 40)
        F.draw_text(d, (M, y), line, weight, s, page.fg)
        y += int(size * 1.12)
    return y


def _fmt(n: float) -> str:
    return f"{n:,.0f}"


def _duration_phrase(minutes: float) -> str:
    if minutes >= 60 * 24 * 2:
        return f"{minutes / 1440:.1f} days"
    if minutes >= 120:
        return f"{minutes / 60:.0f} hours"
    return f"{minutes:.0f} minutes"


def _md(d) -> str:
    return f"{calendar.month_abbr[d.month]} {d.day}"


def _find_thumb(items: List[Ranked], name: str) -> Optional[str]:
    key = norm(name)
    for it in items:
        if norm(it.name) == key:
            return it.thumb
    return None


# ----------------------------------------------------------------------------- cards


def card_cover(ctx: Ctx) -> Image.Image:
    w = ctx.w
    img, d, page = _new(ctx, 0)

    # Tilted album collage fading into the page background.
    refs = [r.thumb for r in w.top_albums + w.top_tracks + w.top_artists if r.thumb]
    labels = [r.name for r in w.top_albums + w.top_tracks + w.top_artists if r.thumb] or ["wrapped"]
    tile, gap, cols = 380, 28, 4
    layer = Image.new("RGBA", (cols * (tile + gap), cols * (tile + gap)), (0, 0, 0, 0))
    uniq = list(dict.fromkeys(refs))
    names = w.top_albums + w.top_artists + w.top_tracks
    for i in range(cols * cols):
        if uniq:
            ref = uniq[i % len(uniq)]
            art = ctx.art(ref)
            label = labels[i % len(labels)]
        else:
            art, label = None, (names[i % len(names)].name if names else f"{i}")
        x, y = (i % cols) * (tile + gap), (i // cols) * (tile + gap)
        sub = Image.new("RGBA", (tile, tile))
        dr.paste_art(sub, art, (0, 0, tile, tile), 28, label=label, drop_shadow=False)
        layer.paste(sub, (x, y))
    layer = layer.rotate(14, resample=Image.BICUBIC, expand=True)
    dr.paste_clipped(img, layer, (W // 2 - layer.width // 2 + 60, -230), fade=(560, 1250))
    d = ImageDraw.Draw(img)

    y = 1330
    F.draw_text(d, (M, y), "Your", "bold", 80, page.fg)
    size = F.fit_size(ctx.label, "extrabold", 330, CONTENT_W, 90)
    F.draw_text(d, (M - 8, y + int(size * 0.80)), ctx.label, "extrabold", size, page.accent)
    y += int(size * 0.80) + 130
    F.draw_text(d, (M, y), "Wrapped", "extrabold", 130, page.fg)
    return img.convert("RGB")


def card_minutes(ctx: Ctx) -> Image.Image:
    w = ctx.w
    img, d, page = _new(ctx, 1)
    eyebrow(d, page, "Minutes listened")
    headline(d, page, ["You listened", "for a total of"], 320, 84, "bold")

    num = _fmt(w.total_minutes)
    size = F.fit_size(num, "extrabold", 340, CONTENT_W, 100)
    base = 800 + int(size * 0.2)
    F.draw_text(d, (M - 10, base), num, "extrabold", size, page.accent)
    F.draw_text(d, (M, base + 130), "minutes", "bold", 84, page.fg)
    F.draw_text(
        d,
        (M, base + 200),
        f"That's about {_duration_phrase(w.total_minutes)} of music.",
        "medium",
        38,
        page.muted,
    )

    # stat tiles
    y0 = 1190
    tiles = [
        (_fmt(w.total_plays), "plays"),
        (_fmt(w.unique_artists), "artists"),
        (_fmt(w.unique_tracks), "different songs"),
    ]
    gap = 24
    tw = (CONTENT_W - gap * 2) // 3
    for i, (val, cap) in enumerate(tiles):
        x = M + i * (tw + gap)
        dr.fill_rrect(img, (x, y0, x + tw, y0 + 230), 36, page.panel + (255,))
        s = F.fit_size(val, "extrabold", 68, tw - 40, 34)
        F.draw_text(d, (x + 28, y0 + 112), val, "extrabold", s, page.fg)
        F.draw_text(d, (x + 28, y0 + 172), cap, "medium", 28, page.muted)

    # days-with-music bar
    y1 = 1500
    F.draw_text(d, (M, y1), "Days with music", "semibold", 34, page.fg)
    F.draw_text(d, (W - M, y1), f"{w.active_days} of {w.period_days}", "bold", 34, page.accent, "r")
    dr.fill_rrect(img, (M, y1 + 34, W - M, y1 + 66), 16, page.faint + (255,))
    frac = min(1.0, w.active_days / max(1, w.period_days))
    dr.fill_rrect(img, (M, y1 + 34, M + max(32, int(CONTENT_W * frac)), y1 + 66), 16, page.accent + (255,))
    return img.convert("RGB")


def _top_list(
    ctx: Ctx,
    idx: int,
    eyebrow_text: str,
    title_lines: List[str],
    items: List[Ranked],
    *,
    circle: bool,
    show_minutes: bool,
) -> Image.Image:
    img, d, page = _new(ctx, idx)
    eyebrow(d, page, eyebrow_text)
    headline(d, page, title_lines, 300, 88)

    def stat(it: Ranked) -> str:
        if show_minutes:
            return f"{_fmt(it.minutes)} min · {_fmt(it.plays)} plays"
        return f"{_fmt(it.plays)} play" + ("" if it.plays == 1 else "s")

    # hero (#1)
    hero = items[0]
    hs = 440
    hy = 470
    dr.paste_art(img, ctx.art(hero.thumb), (M, hy, M + hs, hy + hs), 44, label=hero.name, circle=circle)
    d = ImageDraw.Draw(img)
    tx = M + hs + 48
    tw = W - M - tx
    F.draw_text(d, (tx, hy + 112), "#1", "extrabold", 120, page.accent)
    y = hy + 200
    lines = F.wrap(hero.name, "bold", 52, tw, 3)
    for ln in lines:
        F.draw_text(d, (tx, y), ln, "bold", 52, page.fg)
        y += 62
    if hero.subtitle:
        F.draw_text(d, (tx, y + 4), F.ellipsize(hero.subtitle, "medium", 32, tw), "medium", 32, page.muted)
        y += 46
    F.draw_text(d, (tx, y + 18), stat(hero), "semibold", 30, page.accent)

    # ranks 2..5
    row_h = 196
    y0 = hy + hs + 90
    for n, it in enumerate(items[1:5], start=2):
        top = y0 + (n - 2) * row_h
        F.draw_text(d, (M, top + 90), str(n), "extrabold", 64, page.accent)
        ax = M + 92
        dr.paste_art(
            img,
            ctx.art(it.thumb),
            (ax, top, ax + 144, top + 144),
            24 if not circle else 0,
            label=it.name,
            circle=circle,
            drop_shadow=False,
        )
        d = ImageDraw.Draw(img)
        nx = ax + 144 + 36
        right_w = 210
        max_w = W - M - nx - (right_w if not show_minutes else 0)
        F.draw_text(d, (nx, top + 62), F.ellipsize(it.name, "semibold", 42, max_w), "semibold", 42, page.fg)
        sub = it.subtitle if it.subtitle else ""
        if show_minutes:
            sub = stat(it)
        if sub:
            F.draw_text(d, (nx, top + 112), F.ellipsize(sub, "regular", 30, max_w), "regular", 30, page.muted)
        if not show_minutes:
            F.draw_text(d, (W - M, top + 72), _fmt(it.plays), "extrabold", 44, page.accent, "r")
            F.draw_text(
                d, (W - M, top + 112), "plays" if it.plays != 1 else "play", "medium", 26, page.muted, "r"
            )
    return img.convert("RGB")


def card_artists(ctx: Ctx) -> Image.Image:
    return _top_list(
        ctx, 2, "Top artists", ["Your top", "artists"], ctx.w.top_artists, circle=True, show_minutes=True
    )


def card_songs(ctx: Ctx) -> Image.Image:
    return _top_list(
        ctx, 3, "Top songs", ["Your top", "songs"], ctx.w.top_tracks, circle=False, show_minutes=False
    )


def card_albums(ctx: Ctx) -> Image.Image:
    return _top_list(
        ctx, 4, "Top albums", ["Your top", "albums"], ctx.w.top_albums, circle=False, show_minutes=False
    )


def card_genres(ctx: Ctx) -> Image.Image:
    w = ctx.w
    img, d, page = _new(ctx, 5)
    eyebrow(d, page, "Top genres")
    headline(d, page, ["Your top", "genres"], 300, 88)

    top = w.top_genres[0]
    size = F.fit_size(top.name, "extrabold", 160, CONTENT_W, 56)
    F.draw_text(d, (M - 6, 640 + int(size * 0.55)), top.name, "extrabold", size, page.accent)
    F.draw_text(
        d,
        (M, 640 + int(size * 0.55) + 62),
        f"{top.share * 100:.0f}% of your listening",
        "semibold",
        38,
        page.fg,
    )

    y = 960
    shown = w.top_genres[1:5]
    biggest = max(g.share for g in shown) or 1  # bars are scaled to the rows shown
    for g in shown:
        F.draw_text(d, (M, y + 46), F.ellipsize(g.name, "bold", 46, CONTENT_W - 200), "bold", 46, page.fg)
        F.draw_text(d, (W - M, y + 46), f"{g.share * 100:.0f}%", "bold", 46, page.accent, "r")
        dr.fill_rrect(img, (M, y + 74, W - M, y + 106), 16, page.faint + (255,))
        dr.fill_rrect(
            img,
            (M, y + 74, M + max(32, int(CONTENT_W * g.share / biggest)), y + 106),
            16,
            page.accent + (255,),
        )
        y += 170
    return img.convert("RGB")


def _hour_label(h: int) -> str:
    return f"{h % 12 or 12}{'a' if h < 12 else 'p'}"


def card_personality(ctx: Ctx) -> Image.Image:
    from ..stats import DAYPARTS

    w = ctx.w
    img, d, page = _new(ctx, 6)
    eyebrow(d, page, "Listening personality")
    F.draw_text(d, (M, 300), "You are", "bold", 64, page.muted)
    y = 410
    for ln in F.wrap(w.persona or "", "extrabold", 104, CONTENT_W, 2):
        s = F.fit_size(ln, "extrabold", 104, CONTENT_W, 56)
        F.draw_text(d, (M, y), ln, "extrabold", s, page.accent)
        y += 118
    for ln in F.wrap(w.persona_blurb or "", "medium", 38, CONTENT_W, 3):
        F.draw_text(d, (M, y + 10), ln, "medium", 38, page.fg)
        y += 54

    # 24h chart
    cy0, ch = 1080, 340
    peak = max(w.hourly_minutes) or 1
    gap, bw = 6, (CONTENT_W - 6 * 23) / 24
    hours = set(DAYPARTS.get(w.daypart or "", ()))
    for h in range(24):
        x = M + h * (bw + gap)
        hh = max(10, int(ch * w.hourly_minutes[h] / peak))
        col = page.accent if h in hours else page.faint
        dr.fill_rrect(img, (x, cy0 + ch - hh, x + bw, cy0 + ch), 10, col + (255,))
    for h in (0, 6, 12, 18):
        F.draw_text(d, (M + h * (bw + gap), cy0 + ch + 44), _hour_label(h), "medium", 28, page.muted)
    if w.peak_hour is not None:
        ph = w.peak_hour
        F.draw_text(d, (M, cy0 - 36), "When you listen", "semibold", 34, page.fg)
        F.draw_text(
            d,
            (W - M, cy0 - 36),
            f"Peak: {ph % 12 or 12} {'AM' if ph < 12 else 'PM'}",
            "bold",
            34,
            page.accent,
            "r",
        )

    # style panel
    py = 1520
    dr.fill_rrect(img, (M, py, W - M, py + 240), 40, page.panel + (255,))
    F.draw_text(d, (M + 44, py + 68), "LISTENING STYLE", "bold", 24, page.muted)
    F.draw_text(d, (M + 44, py + 134), w.style or "", "extrabold", 56, page.fg)
    for i, ln in enumerate(F.wrap(w.style_blurb or "", "regular", 28, CONTENT_W - 88, 2)):
        F.draw_text(d, (M + 44, py + 180 + i * 36), ln, "regular", 28, page.muted)
    return img.convert("RGB")


def card_top_day(ctx: Ctx) -> Image.Image:
    w = ctx.w
    td = w.top_day
    img, d, page = _new(ctx, 7)
    eyebrow(d, page, "Biggest day")
    headline(d, page, ["Your biggest", "listening day"], 300, 82)

    day = td.day
    F.draw_text(d, (M, 560), day.strftime("%A"), "semibold", 48, page.muted)
    big = f"{calendar.month_name[day.month]} {day.day}"
    s = F.fit_size(big, "extrabold", 150, CONTENT_W, 60)
    F.draw_text(d, (M - 4, 560 + int(s * 0.92)), big, "extrabold", s, page.accent)
    y = 560 + int(s * 0.92) + 80
    F.draw_text(d, (M, y), f"{_fmt(td.minutes)} minutes", "bold", 64, page.fg)
    F.draw_text(
        d, (M, y + 62), f"{_fmt(td.plays)} songs · mostly {td.top_artist}"[:80], "medium", 34, page.muted
    )

    # stat panels
    tiles = [
        (
            f"{w.longest_streak.days}",
            "day streak",
            (
                f"{_md(w.longest_streak.start)} – {_md(w.longest_streak.end)}"
                if w.longest_streak.start
                else ""
            ),
        ),
        (f"{w.active_days}", "active days", f"Music on {w.active_days} of {w.period_days} days"),
    ]
    if w.new_artists:
        sub = f"Top find: {w.top_new_artist.name}" if w.top_new_artist else "Discovered this period"
        tiles.append((f"{w.new_artists}", "new artists", sub))
    py = 1080
    for val, unit, sub in tiles:
        dr.fill_rrect(img, (M, py, W - M, py + 190), 40, page.panel + (255,))
        s = F.fit_size(val, "extrabold", 96, 250, 50)
        F.draw_text(d, (M + 44, py + 124), val, "extrabold", s, page.accent)
        tx = M + 44 + 250
        F.draw_text(d, (tx, py + 82), unit, "bold", 44, page.fg)
        F.draw_text(
            d, (tx, py + 132), F.ellipsize(sub, "regular", 27, W - M - 30 - tx), "regular", 27, page.muted
        )
        py += 220
    return img.convert("RGB")


def card_months(ctx: Ctx) -> Image.Image:
    w = ctx.w
    img, d, page = _new(ctx, 8)
    mm = w.monthly_minutes
    best = max(range(len(mm)), key=lambda i: mm[i][1])
    eyebrow(d, page, "Month by month")
    headline(d, page, ["Your top", "month"], 300, 88)

    name = mm[best][0].split()[0]
    full = next((calendar.month_name[i] for i in range(1, 13) if calendar.month_abbr[i] == name), name)
    F.draw_text(
        d, (M - 4, 650), full, "extrabold", F.fit_size(full, "extrabold", 150, CONTENT_W, 60), page.accent
    )
    F.draw_text(d, (M, 730), f"{_fmt(mm[best][1])} minutes", "bold", 56, page.fg)

    n = len(mm)
    gap = 14
    bw = (CONTENT_W - gap * (n - 1)) / n
    cy0, ch = 1000, 640
    peak = max(m for _, m in mm) or 1
    for i, (lab, val) in enumerate(mm):
        x = M + i * (bw + gap)
        hh = max(10, int(ch * val / peak))
        col = page.accent if i == best else page.faint
        dr.fill_rrect(img, (x, cy0 + ch - hh, x + bw, cy0 + ch), min(18, bw / 2), col + (255,))
        F.draw_text(
            d, (x + bw / 2, cy0 + ch + 44), lab.split()[0][:3], "medium", 24 if n > 9 else 28, page.muted, "m"
        )
    return img.convert("RGB")


def card_summary(ctx: Ctx) -> Image.Image:
    w = ctx.w
    img, d, page = _new(ctx, 9)

    # header: title left, #1 artist art right
    art_s = 360
    ax, ay = W - M - art_s, 130
    top_artist = w.top_artists[0] if w.top_artists else None
    dr.paste_art(
        img,
        ctx.art(top_artist.thumb if top_artist else None),
        (ax, ay, ax + art_s, ay + art_s),
        48,
        label=top_artist.name if top_artist else "wrapped",
    )
    d = ImageDraw.Draw(img)
    eyebrow(d, page, "Your wrapped", 168)
    lw = ax - M - 30
    s = F.fit_size(ctx.label, "extrabold", 170, lw, 54)
    F.draw_text(d, (M - 6, 168 + 40 + int(s * 0.8)), ctx.label, "extrabold", s, page.accent)
    F.draw_text(d, (M, 168 + 40 + int(s * 0.8) + 92), "Wrapped", "extrabold", 84, page.fg)

    # two list panels
    py, ph = 580, 780
    colw = (CONTENT_W - 28) // 2
    for ci, (heading, items, is_song) in enumerate(
        [("Top artists", w.top_artists[:5], False), ("Top songs", w.top_tracks[:5], True)]
    ):
        x0 = M + ci * (colw + 28)
        dr.fill_rrect(img, (x0, py, x0 + colw, py + ph), 40, page.panel + (255,))
        F.draw_text(d, (x0 + 36, py + 78), heading.upper(), "bold", 26, page.accent)
        for n, it in enumerate(items, start=1):
            ry = py + 160 + (n - 1) * 124
            F.draw_text(d, (x0 + 36, ry + 30), str(n), "extrabold", 40, page.accent)
            tx = x0 + 36 + 54
            mw = colw - 36 - 54 - 24
            F.draw_text(d, (tx, ry + 24), F.ellipsize(it.name, "semibold", 32, mw), "semibold", 32, page.fg)
            sub = it.subtitle if is_song else f"{_fmt(it.plays)} plays"
            F.draw_text(d, (tx, ry + 64), F.ellipsize(sub, "regular", 25, mw), "regular", 25, page.muted)

    # stat tiles
    ty = py + ph + 28
    th = 320
    half = (CONTENT_W - 28) // 2
    dr.fill_rrect(img, (M, ty, M + half, ty + th), 40, page.panel + (255,))
    F.draw_text(d, (M + 36, ty + 70), "MINUTES LISTENED", "bold", 24, page.accent)
    num = _fmt(w.total_minutes)
    s = F.fit_size(num, "extrabold", 110, half - 72, 44)
    F.draw_text(d, (M + 36, ty + 70 + 40 + int(s * 0.85)), num, "extrabold", s, page.fg)
    F.draw_text(d, (M + 36, ty + th - 36), f"{_fmt(w.total_plays)} plays", "medium", 27, page.muted)

    x1 = M + half + 28
    dr.fill_rrect(img, (x1, ty, x1 + half, ty + th), 40, page.panel + (255,))
    if w.top_genres:
        F.draw_text(d, (x1 + 36, ty + 70), "TOP GENRE", "bold", 24, page.accent)
        g = w.top_genres[0]
        s = F.fit_size(g.name, "extrabold", 72, half - 72, 30)
        F.draw_text(d, (x1 + 36, ty + 70 + 40 + int(s * 0.95)), g.name, "extrabold", s, page.fg)
        F.draw_text(
            d, (x1 + 36, ty + th - 36), f"{g.share * 100:.0f}% of listening", "medium", 27, page.muted
        )
    elif w.top_albums:
        F.draw_text(d, (x1 + 36, ty + 70), "TOP ALBUM", "bold", 24, page.accent)
        a = w.top_albums[0]
        for i, ln in enumerate(F.wrap(a.name, "extrabold", 44, half - 72, 2)):
            F.draw_text(d, (x1 + 36, ty + 130 + i * 52), ln, "extrabold", 44, page.fg)
        F.draw_text(d, (x1 + 36, ty + th - 36), a.subtitle, "medium", 27, page.muted)

    return img.convert("RGB")


# ----------------------------------------------------------------------------- registry

CARDS: List[Tuple[str, Callable[[Ctx], Image.Image], Callable[[Wrapped], bool]]] = [
    ("cover", card_cover, lambda w: w.total_plays > 0),
    ("minutes", card_minutes, lambda w: w.total_plays > 0),
    ("top-artists", card_artists, lambda w: bool(w.top_artists)),
    ("top-songs", card_songs, lambda w: bool(w.top_tracks)),
    ("top-albums", card_albums, lambda w: bool(w.top_albums)),
    ("top-genres", card_genres, lambda w: len(w.top_genres) >= 2),
    ("personality", card_personality, lambda w: w.total_plays > 0),
    ("top-day", card_top_day, lambda w: w.top_day is not None),
    ("months", card_months, lambda w: sum(1 for _, m in w.monthly_minutes if m > 0) >= 3),
    ("summary", card_summary, lambda w: bool(w.top_artists)),
]
