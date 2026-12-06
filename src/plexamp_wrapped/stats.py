"""Turn a list of :class:`~plexamp_wrapped.models.Play` into 'Wrapped' statistics."""

from __future__ import annotations

import calendar
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Dict, Iterable, List, Optional, Tuple

from .models import Play

# Hours of the day (local time) that make up each listening "daypart".
DAYPARTS = {
    "early": range(5, 9),
    "morning": range(9, 12),
    "afternoon": range(12, 17),
    "evening": range(17, 22),
    "night": (22, 23, 0, 1, 2, 3, 4),
}

PERSONAS = {
    "early": (
        "The Early Bird",
        "You kick off the day with a soundtrack, before most people have had coffee.",
    ),
    "morning": ("The Morning Maestro", "Mid-morning is your prime time: focused, caffeinated and in tune."),
    "afternoon": ("The Afternoon Cruiser", "You keep the music flowing through the day's busiest hours."),
    "evening": (
        "The Golden Hour Listener",
        "Evenings are for turning it up and unwinding with great tracks.",
    ),
    "night": ("The Night Owl", "When the world goes quiet, your music gets loud."),
}

STYLES = {
    "replayer": ("Replayer", "You find the songs you love and run them back again and again."),
    "explorer": ("Explorer", "You rarely repeat yourself, always hunting for the next great track."),
    "balanced": ("All-Rounder", "A healthy mix of old favourites and fresh discoveries."),
}


@dataclass
class Ranked:
    """One row of a top-N chart."""

    name: str
    plays: int
    minutes: float
    subtitle: str = ""  # e.g. the artist for a song or album
    thumb: Optional[str] = None  # opaque artwork reference (see Source.artwork)


@dataclass
class GenreShare:
    name: str
    share: float  # 0..1 of all genre-tagged listening
    plays: float


@dataclass
class TopDay:
    day: date
    minutes: float
    plays: int
    top_artist: Optional[str] = None


@dataclass
class Streak:
    days: int
    start: Optional[date] = None
    end: Optional[date] = None


@dataclass
class Wrapped:
    """Everything the renderer needs. All fields are plain, JSON-friendly data."""

    user: str
    label: str  # e.g. "2026"
    start: date
    end: date  # inclusive
    total_minutes: float = 0.0
    total_plays: int = 0
    unique_tracks: int = 0
    unique_artists: int = 0
    unique_albums: int = 0
    active_days: int = 0
    period_days: int = 0
    top_tracks: List[Ranked] = field(default_factory=list)
    top_artists: List[Ranked] = field(default_factory=list)
    top_albums: List[Ranked] = field(default_factory=list)
    top_genres: List[GenreShare] = field(default_factory=list)
    hourly_minutes: List[float] = field(default_factory=lambda: [0.0] * 24)
    daypart: Optional[str] = None
    persona: Optional[str] = None
    persona_blurb: Optional[str] = None
    style: Optional[str] = None
    style_blurb: Optional[str] = None
    top_day: Optional[TopDay] = None
    longest_streak: Streak = field(default_factory=lambda: Streak(0))
    monthly_minutes: List[Tuple[str, float]] = field(default_factory=list)
    new_artists: Optional[int] = None  # None => history too short to tell
    top_new_artist: Optional[Ranked] = None
    peak_hour: Optional[int] = None
    rank_by: str = "plays"

    def to_dict(self) -> dict:
        def conv(v):
            if isinstance(v, date):
                return v.isoformat()
            if isinstance(v, dict):
                return {k: conv(x) for k, x in v.items()}
            if isinstance(v, (list, tuple)):
                return [conv(x) for x in v]
            return v

        return conv(asdict(self))


# --------------------------------------------------------------------------- time


def get_tz(name: Optional[str]) -> Optional[tzinfo]:
    """Resolve an IANA timezone name. ``None``/"local" means the system zone."""
    if not name or name.lower() == "local":
        return None
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception as exc:  # unknown key or missing tzdata
        raise ValueError(f"Unknown timezone {name!r}: {exc}") from exc


def localize(ts: float, tz: Optional[tzinfo]) -> datetime:
    return datetime.fromtimestamp(ts, tz)


def day_start_ts(d: date, tz: Optional[tzinfo]) -> float:
    return datetime.combine(d, time.min, tzinfo=tz).timestamp()


def in_window(plays: Iterable[Play], start: date, end: date, tz: Optional[tzinfo] = None) -> List[Play]:
    """Plays whose local date falls within ``[start, end]`` (inclusive)."""
    lo, hi = day_start_ts(start, tz), day_start_ts(end + timedelta(days=1), tz)
    return [p for p in plays if lo <= p.ts < hi]


# --------------------------------------------------------------------------- helpers

_ws = re.compile(r"\s+")


def norm(text: str) -> str:
    return _ws.sub(" ", (text or "").strip()).casefold()


def _canonical(names: Counter) -> str:
    # Most common spelling; ties resolved alphabetically for determinism.
    return sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


class _Bucket:
    __slots__ = ("names", "plays", "ms", "thumbs", "sub")

    def __init__(self) -> None:
        self.names: Counter = Counter()
        self.plays = 0
        self.ms = 0
        self.thumbs: Counter = Counter()
        self.sub: Counter = Counter()

    def add(self, name: str, ms: int, thumb: Optional[str], sub: str = "") -> None:
        self.names[name] += 1
        self.plays += 1
        self.ms += ms
        if thumb:
            self.thumbs[thumb] += 1
        if sub:
            self.sub[sub] += 1

    def ranked(self) -> Ranked:
        return Ranked(
            name=_canonical(self.names),
            plays=self.plays,
            minutes=round(self.ms / 60000, 1),
            subtitle=_canonical(self.sub) if self.sub else "",
            thumb=_canonical(self.thumbs) if self.thumbs else None,
        )


def _sort_key(rank_by: str):
    if rank_by == "minutes":
        return lambda b: (-b.ms, -b.plays, norm(_canonical(b.names)))
    return lambda b: (-b.plays, -b.ms, norm(_canonical(b.names)))


def filter_plays(plays: Iterable[Play], min_played_seconds: float = 30.0) -> List[Play]:
    """Drop skips. Like Spotify, a play counts after ~30 seconds of listening.

    Tracks shorter than a minute only need half their length to count.
    """
    out = []
    for p in plays:
        need = min_played_seconds * 1000
        if p.duration_ms:
            need = min(need, p.duration_ms * 0.5)
        if p.played_ms >= need:
            out.append(p)
    return out


def _longest_streak(days: Iterable[date]) -> Streak:
    ordered = sorted(set(days))
    best = Streak(0)
    run_start = prev = None
    run = 0
    for d in ordered:
        if prev is not None and d - prev == timedelta(days=1):
            run += 1
        else:
            run_start, run = d, 1
        prev = d
        if run > best.days:
            best = Streak(run, run_start, d)
    return best


def _month_range(start: date, end: date) -> List[Tuple[int, int]]:
    months, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        months.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return months


# --------------------------------------------------------------------------- main entry


def compute(
    plays: Iterable[Play],
    *,
    user: str,
    start: date,
    end: date,
    label: Optional[str] = None,
    tz: Optional[tzinfo] = None,
    rank_by: str = "plays",
    top_n: int = 10,
    min_played_seconds: float = 30.0,
) -> Wrapped:
    """Compute Wrapped stats for ``[start, end]`` (inclusive, in ``tz`` local days).

    ``plays`` should be the user's *entire* history when possible: plays from
    before ``start`` are used to work out which artists are genuinely new.
    """
    if end < start:
        raise ValueError("end date is before start date")
    if rank_by not in ("plays", "minutes"):
        raise ValueError("rank_by must be 'plays' or 'minutes'")

    all_plays = filter_plays(plays, min_played_seconds)
    start_ts = day_start_ts(start, tz)
    end_ts = day_start_ts(end + timedelta(days=1), tz)
    window = [p for p in all_plays if start_ts <= p.ts < end_ts]

    if label is None:
        full_year = (
            start.year == end.year and (start.month, start.day) == (1, 1) and (end.month, end.day) == (12, 31)
        )
        label = str(start.year) if full_year else f"{start.isoformat()} to {end.isoformat()}"

    w = Wrapped(
        user=user,
        label=label,
        start=start,
        end=end,
        period_days=(end - start).days + 1,
        rank_by=rank_by,
    )
    if not window:
        return w

    tracks: Dict[Tuple[str, str], _Bucket] = defaultdict(_Bucket)
    artists: Dict[str, _Bucket] = defaultdict(_Bucket)
    albums: Dict[Tuple[str, str], _Bucket] = defaultdict(_Bucket)
    genre_weight: Dict[str, float] = defaultdict(float)
    genre_names: Dict[str, Counter] = defaultdict(Counter)
    genre_plays: Dict[str, float] = defaultdict(float)
    hourly = [0.0] * 24
    by_day_ms: Dict[date, int] = defaultdict(int)
    by_day_plays: Dict[date, int] = defaultdict(int)
    by_day_artist: Dict[date, Counter] = defaultdict(Counter)
    by_month_ms: Dict[Tuple[int, int], int] = defaultdict(int)

    for p in window:
        a_key = norm(p.artist)
        t_key = (a_key, norm(p.title))
        al_key = (a_key, norm(p.album))
        tracks[t_key].add(p.title, p.played_ms, p.album_thumb, p.artist)
        artists[a_key].add(p.artist, p.played_ms, p.artist_thumb or None)
        # Fall back to album art for the artist if no artist photo exists.
        if not p.artist_thumb and p.album_thumb:
            artists[a_key].thumbs[p.album_thumb] += 0  # keep key, rank below real photos
        albums[al_key].add(p.album or "Unknown Album", p.played_ms, p.album_thumb, p.artist)

        seen = set()
        gl = []
        for g in p.genres:
            n = norm(g)
            if n and n not in seen:
                seen.add(n)
                gl.append(g.strip())
        for g in gl:
            k = norm(g)
            genre_weight[k] += p.played_ms / len(gl)
            genre_plays[k] += 1 / len(gl)
            genre_names[k][g] += 1

        dt = localize(p.ts, tz)
        # Spread the listening across the hours it actually covered.
        remaining = p.played_ms / 60000
        cursor = dt
        while remaining > 1e-9:
            hour_end = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            span = min(remaining, (hour_end - cursor).total_seconds() / 60 or 1e-3)
            hourly[cursor.hour] += span
            remaining -= span
            cursor = hour_end
        d = dt.date()
        by_day_ms[d] += p.played_ms
        by_day_plays[d] += 1
        by_day_artist[d][p.artist] += p.played_ms
        by_month_ms[(dt.year, dt.month)] += p.played_ms

    key = _sort_key(rank_by)
    w.total_plays = len(window)
    w.total_minutes = round(sum(p.played_ms for p in window) / 60000, 1)
    w.unique_tracks = len(tracks)
    w.unique_artists = len(artists)
    w.unique_albums = len(albums)
    w.active_days = len(by_day_ms)
    w.top_tracks = [b.ranked() for b in sorted(tracks.values(), key=key)[:top_n]]
    w.top_artists = [b.ranked() for b in sorted(artists.values(), key=key)[:top_n]]
    w.top_albums = [b.ranked() for b in sorted(albums.values(), key=key)[:top_n]]

    total_gw = sum(genre_weight.values())
    if total_gw > 0:
        gs = sorted(genre_weight, key=lambda k: (-genre_weight[k], k))[:top_n]
        w.top_genres = [
            GenreShare(_canonical(genre_names[k]), genre_weight[k] / total_gw, round(genre_plays[k], 1))
            for k in gs
        ]

    w.hourly_minutes = [round(h, 1) for h in hourly]
    part_minutes = {part: sum(hourly[h] for h in hrs) for part, hrs in DAYPARTS.items()}
    w.daypart = max(part_minutes, key=lambda k: (part_minutes[k], k))
    w.persona, w.persona_blurb = PERSONAS[w.daypart]
    w.peak_hour = max(range(24), key=lambda h: (hourly[h], -h))

    ratio = w.unique_tracks / w.total_plays
    style = "replayer" if ratio <= 0.35 else "explorer" if ratio >= 0.7 else "balanced"
    w.style, w.style_blurb = STYLES[style]

    best_day = max(by_day_ms, key=lambda d: (by_day_ms[d], d))
    top_artist_that_day = by_day_artist[best_day].most_common(1)[0][0]
    w.top_day = TopDay(
        best_day, round(by_day_ms[best_day] / 60000, 1), by_day_plays[best_day], top_artist_that_day
    )
    w.longest_streak = _longest_streak(by_day_ms)

    months = _month_range(start, end)
    if len(months) <= 13:
        multi_year = start.year != end.year
        w.monthly_minutes = [
            (
                calendar.month_abbr[m] + (f" {str(y)[2:]}" if multi_year else ""),
                round(by_month_ms.get((y, m), 0) / 60000, 1),
            )
            for y, m in months
        ]

    # New artists: first-ever play lands inside the window. Only meaningful when
    # there is history *before* the window to compare against.
    first_seen: Dict[str, int] = {}
    for p in all_plays:
        k = norm(p.artist)
        if k not in first_seen or p.ts < first_seen[k]:
            first_seen[k] = p.ts
    earliest = min(p.ts for p in all_plays)
    if earliest < start_ts - 7 * 86400:
        new_keys = {k for k, ts in first_seen.items() if start_ts <= ts < end_ts and k in artists}
        w.new_artists = len(new_keys)
        if new_keys:
            best = sorted((artists[k] for k in new_keys), key=key)[0]
            w.top_new_artist = best.ranked()

    return w
