"""Shared fixtures: tiny synthetic Plex / Tautulli databases and Play factories."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from plexamp_wrapped.models import Play


def ts(y, m, d, h=12, mi=0) -> int:
    """UTC epoch seconds."""
    return int(datetime(y, m, d, h, mi, tzinfo=timezone.utc).timestamp())


def make_play(
    day=(2026, 3, 1), hour=12, title="Song", artist="Artist", album="Album", ms=180_000, **kw
) -> Play:
    return Play(
        ts=ts(*day, hour),
        title=title,
        artist=artist,
        album=album,
        played_ms=ms,
        duration_ms=kw.pop("duration_ms", ms),
        **kw,
    )


@pytest.fixture
def plex_db(tmp_path) -> str:
    """Two accounts, two artists, one compilation, a deleted track."""
    path = tmp_path / "com.plexapp.plugins.library.db"
    c = sqlite3.connect(path)
    c.executescript(
        """
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE metadata_items (id INTEGER PRIMARY KEY, parent_id INTEGER, metadata_type INTEGER,
            guid TEXT, title TEXT, original_title TEXT, year INTEGER, "index" INTEGER);
        CREATE TABLE media_items (id INTEGER PRIMARY KEY, metadata_item_id INTEGER, duration INTEGER);
        CREATE TABLE metadata_item_views (id INTEGER PRIMARY KEY, account_id INTEGER, guid TEXT,
            metadata_type INTEGER, grandparent_title TEXT, parent_title TEXT, title TEXT, viewed_at INTEGER);
        CREATE TABLE tags (id INTEGER PRIMARY KEY, tag TEXT, tag_type INTEGER);
        CREATE TABLE taggings (id INTEGER PRIMARY KEY, metadata_item_id INTEGER, tag_id INTEGER, "index" INTEGER);
        """
    )
    c.executemany("INSERT INTO accounts VALUES (?,?)", [(0, None), (1, "alice"), (2, "bob")])
    items = [
        # artists (8), albums (9), tracks (10)
        (1, None, 8, "plex://artist/a1", "Neon Harbor", None, None, None),
        (2, 1, 9, "plex://album/al1", "Midnight", None, 2020, None),
        (3, 2, 10, "plex://track/t1", "Transit", None, 2020, 1),
        (4, 2, 10, "plex://track/t2", "Glass", None, 2020, 2),
        (5, None, 8, "plex://artist/va", "Various Artists", None, None, None),
        (6, 5, 9, "plex://album/comp", "Hits Vol 1", None, 2019, None),
        (7, 6, 10, "plex://track/t3", "Banger", "Real Performer", 2019, 1),
    ]
    c.executemany("INSERT INTO metadata_items VALUES (?,?,?,?,?,?,?,?)", items)
    c.executemany(
        "INSERT INTO media_items VALUES (?,?,?)", [(1, 3, 200_000), (2, 4, 100_000), (3, 7, 240_000)]
    )
    c.executemany(
        "INSERT INTO tags VALUES (?,?,?)",
        [(1, "Synthwave", 1), (2, "Electronic", 1), (3, "Pop", 1), (4, "Decoy", 4)],
    )
    c.executemany(
        "INSERT INTO taggings VALUES (?,?,?,?)", [(1, 1, 1, 0), (2, 1, 2, 1), (3, 6, 3, 0), (4, 1, 4, 0)]
    )
    views = [
        (1, 1, "plex://track/t1", 10, "Neon Harbor", "Midnight", "Transit", ts(2026, 2, 1, 22)),
        (2, 1, "plex://track/t1", 10, "Neon Harbor", "Midnight", "Transit", ts(2026, 2, 2, 23)),
        (3, 1, "plex://track/t2", 10, "Neon Harbor", "Midnight", "Glass", ts(2026, 2, 3, 23)),
        (4, 1, "plex://track/t3", 10, "Various Artists", "Hits Vol 1", "Banger", ts(2026, 2, 3, 23, 30)),
        (5, 1, "plex://track/gone", 10, "Ghost Band", "Lost", "Vanished", ts(2026, 2, 4, 1)),
        (6, 2, "plex://track/t1", 10, "Neon Harbor", "Midnight", "Transit", ts(2026, 2, 5, 10)),
        (7, 1, "plex://movie/m", 1, None, None, "A Movie", ts(2026, 2, 5, 10)),
        (8, 1, "plex://track/t1", 10, "Neon Harbor", "Midnight", "Transit", ts(2025, 12, 31, 12)),
    ]
    c.executemany("INSERT INTO metadata_item_views VALUES (?,?,?,?,?,?,?,?)", views)
    c.commit()
    c.close()
    return str(path)


@pytest.fixture
def tautulli_db(tmp_path) -> str:
    path = tmp_path / "tautulli.db"
    c = sqlite3.connect(path)
    c.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, user_id INTEGER, username TEXT, friendly_name TEXT);
        CREATE TABLE session_history (id INTEGER PRIMARY KEY, reference_id INTEGER, started INTEGER, stopped INTEGER,
            rating_key INTEGER, user_id INTEGER, paused_counter INTEGER DEFAULT 0, parent_rating_key INTEGER,
            grandparent_rating_key INTEGER, media_type TEXT);
        CREATE TABLE session_history_metadata (id INTEGER PRIMARY KEY, title TEXT, parent_title TEXT,
            grandparent_title TEXT, original_title TEXT, duration INTEGER, genres TEXT, year INTEGER,
            thumb TEXT, parent_thumb TEXT, grandparent_thumb TEXT);
        """
    )
    c.executemany(
        "INSERT INTO users VALUES (?,?,?,?)",
        [(1, 0, "Local", ""), (2, 100, "alice", "Alice A"), (3, 200, "bob", "")],
    )
    hist = [
        # id, ref, started, stopped, rating_key, user, paused, parent, grandparent, type
        (1, 1, ts(2026, 3, 1, 10), ts(2026, 3, 1, 10) + 200, 11, 100, 0, 21, 31, "track"),
        # a resumed listen: rows 2+3 share reference_id 2 -> one play of 60+90s
        (2, 2, ts(2026, 3, 1, 11), ts(2026, 3, 1, 11) + 60, 12, 100, 0, 21, 31, "track"),
        (3, 2, ts(2026, 3, 1, 11) + 300, ts(2026, 3, 1, 11) + 400, 12, 100, 10, 21, 31, "track"),
        # a skip (5 seconds)
        (4, 4, ts(2026, 3, 2, 9), ts(2026, 3, 2, 9) + 5, 13, 100, 0, 21, 31, "track"),
        (5, 5, ts(2026, 3, 2, 9), ts(2026, 3, 2, 9) + 100, 14, 200, 0, 22, 32, "track"),
        (6, 6, ts(2026, 3, 2, 9), ts(2026, 3, 2, 9) + 100, 99, 100, 0, 0, 0, "movie"),
    ]
    c.executemany("INSERT INTO session_history VALUES (?,?,?,?,?,?,?,?,?,?)", hist)
    meta = [
        (
            1,
            "Transit",
            "Midnight",
            "Neon Harbor",
            "",
            200_000,
            "Synthwave;Electronic",
            2020,
            "/t/11",
            "/library/metadata/21/thumb/1",
            "/library/metadata/31/thumb/1",
        ),
        (
            2,
            "Glass",
            "Midnight",
            "Neon Harbor",
            "",
            150_000,
            "Synthwave;Electronic",
            2020,
            "/t/12",
            "/library/metadata/21/thumb/1",
            "/library/metadata/31/thumb/1",
        ),
        (
            3,
            "Glass",
            "Midnight",
            "Neon Harbor",
            "",
            150_000,
            "Synthwave;Electronic",
            2020,
            "/t/12",
            "/library/metadata/21/thumb/1",
            "/library/metadata/31/thumb/1",
        ),
        (4, "Skipped", "Midnight", "Neon Harbor", "", 200_000, "", 2020, "", "", ""),
        (5, "Banger", "Hits", "Various Artists", "Real Performer", 240_000, "", 2019, "", "", ""),
        (6, "Film", "", "", "", 7_000_000, "", 2020, "", "", ""),
    ]
    c.executemany("INSERT INTO session_history_metadata VALUES (?,?,?,?,?,?,?,?,?,?,?)", meta)
    c.commit()
    c.close()
    return str(path)
