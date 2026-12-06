"""Font loading with per-glyph fallback (CJK, Cyrillic, ... in artist names)."""

from __future__ import annotations

import glob
import os
from functools import cache, lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import ImageFont

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"

FILES = {
    "regular": "Poppins-Regular.ttf",
    "medium": "Poppins-Medium.ttf",
    "semibold": "Poppins-SemiBold.ttf",
    "bold": "Poppins-Bold.ttf",
    "extrabold": "Poppins-ExtraBold.ttf",
}
BOLD_WEIGHTS = {"semibold", "bold", "extrabold"}

# Candidate fallback fonts (file-name globs, tried in order, per platform dir).
_FALLBACK_BOLD = [
    "NotoSansCJK-Bold*",
    "NotoSans-Bold*",
    "DejaVuSans-Bold*",
    "arialbd*",
    "msgothic*",
    "malgunbd*",
    "YuGothB*",
    "Arial Unicode*",
]
_FALLBACK_REG = [
    "NotoSansCJK-Regular*",
    "NotoSans-Regular*",
    "DejaVuSans.*",
    "arial.*",
    "msgothic*",
    "malgun.*",
    "YuGothR*",
    "Arial Unicode*",
    "Hiragino*",
    "PingFang*",
    "AppleSDGothicNeo*",
]
_FONT_DIRS = [
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "~/.fonts",
    "~/.local/share/fonts",
    "/Library/Fonts",
    "/System/Library/Fonts",
    "~/Library/Fonts",
    "C:/Windows/Fonts",
]


def _find(patterns: List[str]) -> List[str]:
    found: List[str] = []
    for d in _FONT_DIRS:
        d = os.path.expanduser(d)
        if not os.path.isdir(d):
            continue
        for pat in patterns:
            found += glob.glob(os.path.join(d, "**", pat), recursive=True)
    seen, out = set(), []
    for f in found:
        if f.lower().endswith((".ttf", ".otf", ".ttc")) and f not in seen:
            seen.add(f)
            out.append(f)
    return out


@cache
def _fallback_paths(bold: bool) -> Tuple[str, ...]:
    custom = os.environ.get("PLEXAMP_WRAPPED_FONT")
    paths = [custom] if custom and os.path.isfile(custom) else []
    paths += _find(_FALLBACK_BOLD if bold else _FALLBACK_REG)
    return tuple(paths)


@lru_cache(maxsize=256)
def _load(path: str, size: int) -> Optional[ImageFont.FreeTypeFont]:
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return None


def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / FILES[weight]), int(size))


_notdef_cache: Dict[Tuple[str, int], bytes] = {}


def _has_glyph(path: str, f: ImageFont.FreeTypeFont, ch: str) -> bool:
    if ch.isspace():
        return True
    key = (path, 0)
    if key not in _notdef_cache:
        _notdef_cache[key] = bytes(f.getmask("\ue0ff"))  # private-use => .notdef
    mask = f.getmask(ch)
    if mask.size == (0, 0):
        return False
    return bytes(mask) != _notdef_cache[key] or mask.size != f.getmask("\ue0ff").size


@cache
def _char_font(weight: str, ch: str) -> Optional[Tuple[str, bool]]:
    """Return ('primary'|path) font able to draw ``ch`` or None."""
    primary = str(FONT_DIR / FILES[weight])
    f = _load(primary, 40)
    if f is not None and _has_glyph(primary, f, ch):
        return primary, True
    for path in _fallback_paths(weight in BOLD_WEIGHTS):
        ff = _load(path, 40)
        if ff is not None and _has_glyph(path, ff, ch):
            return path, False
    return None


def runs(text: str, weight: str, size: int) -> List[Tuple[str, ImageFont.FreeTypeFont]]:
    """Split ``text`` into runs that each use one font. Unsupported glyphs are dropped."""
    out: List[Tuple[str, ImageFont.FreeTypeFont]] = []
    cur_path, buf = None, ""
    for ch in text:
        found = _char_font(weight, ch)
        if found is None:
            continue
        path = found[0]
        if path != cur_path and buf:
            out.append((buf, _load(cur_path, size)))  # type: ignore[arg-type]
            buf = ""
        cur_path = path
        buf += ch
    if buf:
        out.append((buf, _load(cur_path, size)))  # type: ignore[arg-type]
    return out


def text_width(text: str, weight: str, size: int) -> float:
    return sum(f.getlength(t) for t, f in runs(text, weight, size))


def draw_text(draw, xy, text: str, weight: str, size: int, fill, anchor: str = "l") -> float:
    """Draw ``text`` with its *baseline* at ``xy[1]``. anchor: l(eft), m(iddle), r(ight)."""
    x, y = xy
    width = text_width(text, weight, size)
    if anchor == "m":
        x -= width / 2
    elif anchor == "r":
        x -= width
    for t, f in runs(text, weight, size):
        draw.text((x, y), t, font=f, fill=fill, anchor="ls")
        x += f.getlength(t)
    return width


def ellipsize(text: str, weight: str, size: int, max_w: float) -> str:
    if text_width(text, weight, size) <= max_w:
        return text
    while text and text_width(text + "…", weight, size) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def fit_size(text: str, weight: str, size: int, max_w: float, min_size: int = 24) -> int:
    while size > min_size and text_width(text, weight, size) > max_w:
        size -= 2
    return size


def wrap(text: str, weight: str, size: int, max_w: float, max_lines: int = 2) -> List[str]:
    """Greedy word wrap with ellipsis on overflow. Handles long unbroken words."""
    words = text.split()
    lines: List[str] = []
    cur = ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if text_width(trial, weight, size) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = word
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = ellipsize(lines[-1] + " …", weight, size, max_w)
    return [ellipsize(line, weight, size, max_w) for line in lines] or [""]
