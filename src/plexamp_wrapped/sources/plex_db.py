"""Read listening history straight from a Plex Media Server SQLite database.

File: ``com.plexapp.plugins.library.db`` (see docs/sources.md for its location).
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Dict, List, Optional

from ..models import Play, User, clamp_played, pick_artist
from .base import Source
from .sqlite_util import require_tables, snapshot

TRACK, ALBUM, ARTIST = 10, 9, 8
GENRE_TAG = 1
FALLBACK_TRACK_MS = 210_000


class PlexDBSource(Source):
    name = "plex-db"

    def __init__(self, db_path: str, artwork=None) -> None:
        self.db_path = db_path
        self._artwork = artwork

    def artwork(self):
        return self._artwork

    def list_users(self) -> List[User]:
        with snapshot(self.db_path) as conn:
            require_tables(conn, ["metadata_item_views", "accounts"], "Plex library")
            rows = conn.execute(
                """SELECT a.id, a.name, COUNT(v.id) AS n
                   FROM accounts a
                   JOIN metadata_item_views v ON v.account_id = a.id AND v.metadata_type = ?
                   GROUP BY a.id ORDER BY n DESC""",
                (TRACK,),
            ).fetchall()
        return [User(str(r["id"]), r["name"] or f"account-{r['id']}") for r in rows]

    def fetch_plays(self, user: Optional[User]) -> List[Play]:
        with snapshot(self.db_path) as conn:
            require_tables(
                conn,
                ["metadata_item_views", "metadata_items", "media_items", "tags", "taggings"],
                "Plex library",
            )
            query = (
                "SELECT guid, grandparent_title, parent_title, title, viewed_at "
                "FROM metadata_item_views WHERE metadata_type = ? AND viewed_at IS NOT NULL"
            )
            args: list = [TRACK]
            if user is not None:
                query += " AND account_id = ?"
                args.append(int(user.id))
            views = conn.execute(query + " ORDER BY viewed_at", args).fetchall()
            if not views:
                return []

            # Metadata lookups: tracks are matched to views by their Plex guid.
            durations = {
                r[0]: r[1]
                for r in conn.execute(
                    "SELECT metadata_item_id, MAX(duration) FROM media_items "
                    "WHERE duration IS NOT NULL GROUP BY metadata_item_id"
                )
            }
            tracks: Dict[str, dict] = {}
            for r in conn.execute(
                "SELECT id, guid, parent_id, original_title, year FROM metadata_items "
                "WHERE metadata_type = ? ORDER BY id DESC",
                (TRACK,),
            ):
                tracks[r["guid"]] = dict(r)  # lowest id wins (ORDER BY id DESC, last write)
            albums = {
                r["id"]: dict(r)
                for r in conn.execute(
                    "SELECT id, parent_id, year FROM metadata_items WHERE metadata_type = ?",
                    (ALBUM,),
                )
            }
            genre_rows = conn.execute(
                "SELECT tg.metadata_item_id AS item, t.tag AS tag FROM taggings tg "
                'JOIN tags t ON t.id = tg.tag_id WHERE t.tag_type = ? ORDER BY tg."index"',
                (GENRE_TAG,),
            ).fetchall()
            item_genres: Dict[int, List[str]] = defaultdict(list)
            for r in genre_rows:
                if r["tag"]:
                    item_genres[r["item"]].append(r["tag"])

        known = [d for d in (durations.get(t["id"]) for t in tracks.values()) if d]
        fallback = int(statistics.median(known)) if known else FALLBACK_TRACK_MS

        plays: List[Play] = []
        for v in views:
            t = tracks.get(v["guid"])
            album = albums.get(t["parent_id"]) if t else None
            artist_id = album["parent_id"] if album else None
            duration = durations.get(t["id"]) if t else None
            genres = ()
            if t:
                for item in (artist_id, t["parent_id"], t["id"]):  # artist > album > track
                    if item in item_genres:
                        genres = tuple(item_genres[item])
                        break
            plays.append(
                Play(
                    ts=int(v["viewed_at"]),
                    title=v["title"] or "Unknown Track",
                    artist=pick_artist(v["grandparent_title"], t and t["original_title"]),
                    album=v["parent_title"] or "Unknown Album",
                    # Plex only records a view once most of a track has been heard.
                    played_ms=clamp_played(duration or fallback, duration),
                    duration_ms=duration,
                    genres=genres,
                    year=(t and t["year"]) or (album and album["year"]) or None,
                    album_thumb=f"/library/metadata/{t['parent_id']}/thumb" if t and t["parent_id"] else None,
                    artist_thumb=f"/library/metadata/{artist_id}/thumb" if artist_id else None,
                    track_ref=str(t["id"]) if t else None,
                )
            )
        return plays
