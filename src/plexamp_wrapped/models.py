"""Plain data containers shared by sources, stats and renderers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

VARIOUS_ARTISTS = {"various artists", "various", "va", "compilations"}


@dataclass(frozen=True)
class User:
    """A Plex / Tautulli account."""

    id: str
    name: str


@dataclass
class Play:
    """A single listen of a track, normalised across all data sources."""

    ts: int  # epoch seconds (UTC) when the play started / was recorded
    title: str
    artist: str
    album: str
    played_ms: int  # time actually listened to, in milliseconds
    duration_ms: Optional[int] = None  # full track length, if known
    genres: Tuple[str, ...] = ()
    year: Optional[int] = None
    # Opaque artwork references. Their meaning is source specific (usually a
    # Plex path such as "/library/metadata/123/thumb/1700000000").
    album_thumb: Optional[str] = None
    artist_thumb: Optional[str] = None
    # Source-specific ids used for metadata enrichment (e.g. Plex rating keys).
    track_ref: Optional[str] = None
    artist_ref: Optional[str] = None
    album_ref: Optional[str] = None


def pick_artist(album_artist: str, track_artist: Optional[str]) -> str:
    """Return the artist to credit for a play.

    Compilation albums are filed under "Various Artists", which would swamp the
    charts. Plex stores the real performer in ``originalTitle``; prefer it then.
    """
    album_artist = (album_artist or "").strip()
    track_artist = (track_artist or "").strip()
    if (not album_artist or album_artist.lower() in VARIOUS_ARTISTS) and track_artist:
        return track_artist
    return album_artist or "Unknown Artist"


# Sessions longer than this are almost certainly a player left running while
# paused; cap them so one bogus row cannot distort the totals.
MAX_PLAY_MS = 4 * 60 * 60 * 1000


def clamp_played(played_ms: float, duration_ms: Optional[int] = None) -> int:
    ms = max(0, int(played_ms))
    if duration_ms and duration_ms > 0:
        ms = min(ms, int(duration_ms))
    return min(ms, MAX_PLAY_MS)
