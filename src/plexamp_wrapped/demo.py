"""Synthetic listening history so the tool can be tried without a Plex server."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import List, Optional

from .models import Play, User
from .sources.base import Source

# Entirely fictional artists, albums and tracks.
_ARTISTS = [
    (
        "Neon Harbor",
        ["Synthwave", "Electronic"],
        ["Midnight Transit", "Glass Coast", "Afterglow Drive", "Static Bloom"],
    ),
    (
        "The Velvet Orchards",
        ["Indie", "Folk"],
        ["Paper Lanterns", "Slow Orchard", "June Letters", "Hollow Pines"],
    ),
    ("Maya Calderon", ["Pop", "R&B"], ["Golden Hour Talk", "Sundial", "Honeysuckle", "Bright Side Static"]),
    (
        "Low Tide Radio",
        ["Ambient", "Electronic"],
        ["Salt Air", "Dim Harbor Lights", "Tidal Memory", "Quiet Engines"],
    ),
    (
        "Iron Meridian",
        ["Rock", "Alternative"],
        ["Fault Lines", "Rust & Thunder", "Burn the Map", "Northbound"],
    ),
    ("Kito & The Arcades", ["Pop", "Dance"], ["Pixel Heart", "Extra Life", "Press Start", "Combo Breaker"]),
    (
        "Saint Aurelia",
        ["Classical", "Soundtrack"],
        ["Prelude in Rain", "Winter Study", "Lantern Waltz", "Nocturne No. 4"],
    ),
    (
        "Dusty Crowe",
        ["Country", "Folk"],
        ["Back Road Gospel", "Dust Devil", "Cheap Whiskey Sky", "Porch Light"],
    ),
    ("Vanta Black", ["Hip-Hop", "Rap"], ["Concrete Poetry", "Overtime", "Night Shift", "Skyline Hustle"]),
    ("Lumen Sisters", ["Pop", "Indie"], ["Carousel", "Postcards", "Daylight Savings", "Marigold"]),
    ("Orbital Fern", ["Electronic", "Ambient"], ["Spore", "Greenhouse Effect", "Root System", "Chlorophyll"]),
    (
        "Bad Weather Club",
        ["Alternative", "Rock"],
        ["Umbrella Song", "Flood Warning", "Gray Sundays", "Thunder Snow"],
    ),
]
_ALBUM_SUFFIX = ["", "II", "(Deluxe)"]


class DemoSource(Source):
    name = "demo"

    def __init__(self, year: int, seed: int = 7) -> None:
        self.year = year
        self.seed = seed

    def list_users(self) -> List[User]:
        return [User("1", "Demo Listener")]

    def fetch_plays(self, user: Optional[User]) -> List[Play]:
        rnd = random.Random(self.seed)
        # Preference weights: a few favourites dominate, like real listening.
        weights = [rnd.paretovariate(1.2) for _ in _ARTISTS]
        catalogue = []
        for ai, (artist, genres, titles) in enumerate(_ARTISTS):
            album_names = [
                f"{artist.split()[-1]} {s}".strip() if s else f"{titles[0]} EP" for s in _ALBUM_SUFFIX[:2]
            ]
            for ti, title in enumerate(titles):
                catalogue.append(
                    dict(
                        artist=artist,
                        genres=tuple(genres),
                        title=title,
                        album=album_names[ti % 2],
                        dur=rnd.randint(150, 290) * 1000,
                        w=weights[ai] * rnd.uniform(0.4, 1.6),
                        key=ai * 10 + ti,
                    )
                )
        tot = sum(c["w"] for c in catalogue)
        plays: List[Play] = []
        day = datetime(self.year - 1, 11, 1)  # a bit of history before the year for "new artists"
        end = datetime(self.year, 12, 31)
        while day <= end:
            listening_day = rnd.random() < (0.82 if day.year == self.year else 0.5)
            if listening_day:
                n = int(rnd.gauss(22, 12))
                if rnd.random() < 0.03:
                    n += 90  # a marathon day
                hour_bias = rnd.choices([8, 13, 17, 20, 22], [2, 3, 4, 6, 4])[0]
                t = day.replace(hour=hour_bias % 24, minute=rnd.randint(0, 59))
                for _ in range(max(0, n)):
                    c = rnd.choices(catalogue, [x["w"] for x in catalogue])[0]
                    plays.append(
                        Play(
                            ts=int(t.timestamp()),
                            title=c["title"],
                            artist=c["artist"],
                            album=c["album"],
                            played_ms=c["dur"],
                            duration_ms=c["dur"],
                            genres=c["genres"],
                            year=2020 + c["key"] % 5,
                            album_thumb=f"demo:{c['artist']}|{c['album']}",
                            artist_thumb=f"demo:{c['artist']}",
                        )
                    )
                    t += timedelta(milliseconds=c["dur"])
            day += timedelta(days=1)
        _ = tot
        return plays
