"""Rendering of Wrapped cards to PNG files."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional

from ..artwork import CachedArtwork
from ..stats import Wrapped
from .cards import ART_SIZE, CARDS, Ctx
from .themes import DEFAULT_THEME, THEMES, get_theme

__all__ = ["render_cards", "THEMES", "DEFAULT_THEME", "CARD_NAMES"]

CARD_NAMES = [name for name, _, _ in CARDS]


def render_cards(
    wrapped: Wrapped,
    out_dir: Path,
    *,
    theme: str = DEFAULT_THEME,
    artwork: Optional[CachedArtwork] = None,
    only: Optional[Iterable[str]] = None,
) -> List[Path]:
    """Render all applicable cards into ``out_dir`` and return their paths."""
    wanted = set(only) if only else None
    unknown = (wanted or set()) - set(CARD_NAMES)
    if unknown:
        raise ValueError(
            f"Unknown card(s): {', '.join(sorted(unknown))}. Choose from: {', '.join(CARD_NAMES)}"
        )
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(wrapped, get_theme(theme), artwork)
    if artwork is not None:
        shown = wrapped.top_artists[:5] + wrapped.top_tracks[:5] + wrapped.top_albums[:5]
        artwork.prefetch([r.thumb for r in shown if r.thumb], ART_SIZE)
    paths: List[Path] = []
    n = 0
    for name, fn, applicable in CARDS:
        if wanted is not None and name not in wanted:
            continue
        if not applicable(wrapped):
            continue
        n += 1
        path = out_dir / f"{n:02d}-{name}.png"
        fn(ctx).save(path, "PNG", compress_level=6)
        paths.append(path)
    return paths
