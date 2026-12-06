"""Colour themes. Each theme is a list of 'pages'; cards cycle through them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

RGB = Tuple[int, int, int]


def _hex(s: str) -> RGB:
    s = s.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def mix(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]


@dataclass(frozen=True)
class Page:
    top: RGB
    bottom: RGB
    fg: RGB  # main text
    accent: RGB  # highlights, numbers, bars

    @property
    def mid(self) -> RGB:
        return mix(self.top, self.bottom, 0.5)

    @property
    def muted(self) -> RGB:  # secondary text
        return mix(self.fg, self.mid, 0.30)

    @property
    def panel(self) -> RGB:  # surfaces sitting on the background
        return mix(self.mid, self.fg, 0.10)

    @property
    def faint(self) -> RGB:  # inactive bars, dividers
        return mix(self.mid, self.fg, 0.30)

    @property
    def on_accent(self) -> RGB:  # text drawn on top of the accent colour
        lum = 0.299 * self.accent[0] + 0.587 * self.accent[1] + 0.114 * self.accent[2]
        return (18, 18, 20) if lum > 150 else (255, 255, 255)


def _p(top: str, bottom: str, fg: str, accent: str) -> Page:
    return Page(_hex(top), _hex(bottom), _hex(fg), _hex(accent))


THEMES: Dict[str, List[Page]] = {
    # Charcoal + Plex-style gold, with the occasional bright page.
    "plex": [
        _p("#2B2F33", "#101214", "#FFFFFF", "#E5A00D"),
        _p("#F2B31B", "#C77F00", "#16181A", "#16181A"),
        _p("#1B2B3A", "#0B131B", "#FFFFFF", "#F2B31B"),
        _p("#FFF1CF", "#F7D98B", "#1A1C1E", "#C77F00"),
        _p("#3A2A12", "#150E04", "#FFF4DB", "#F2B31B"),
    ],
    # Loud and colourful, in the spirit of the big streaming services.
    "pop": [
        _p("#7B2FF7", "#3A0CA3", "#FFFFFF", "#FFD60A"),
        _p("#1ED760", "#0B6B34", "#07140C", "#07140C"),
        _p("#FF4D8D", "#9C1250", "#FFFFFF", "#FFE45E"),
        _p("#FFD60A", "#FF8A00", "#1A1203", "#1A1203"),
        _p("#2D46B9", "#141E66", "#FFFFFF", "#7CF2B0"),
    ],
    "sunset": [
        _p("#FF6B6B", "#C2185B", "#FFFFFF", "#FFE9A8"),
        _p("#FFB347", "#F4511E", "#2B0E05", "#2B0E05"),
        _p("#5B247A", "#1B1464", "#FFFFFF", "#FF9E7A"),
        _p("#FFE0C2", "#FFB5A7", "#3A1020", "#C2185B"),
        _p("#F857A6", "#FF5858", "#FFFFFF", "#FFF3B0"),
    ],
    "mono": [
        _p("#1A1A1A", "#000000", "#FFFFFF", "#FFFFFF"),
        _p("#FFFFFF", "#DADADA", "#0A0A0A", "#0A0A0A"),
        _p("#333333", "#111111", "#F2F2F2", "#BDBDBD"),
        _p("#EDEDED", "#BEBEBE", "#0A0A0A", "#0A0A0A"),
        _p("#000000", "#1D1D1D", "#FFFFFF", "#9E9E9E"),
    ],
}

DEFAULT_THEME = "plex"


def get_theme(name: str) -> List[Page]:
    try:
        return THEMES[name]
    except KeyError:
        raise ValueError(f"Unknown theme {name!r}. Choose from: {', '.join(sorted(THEMES))}") from None
