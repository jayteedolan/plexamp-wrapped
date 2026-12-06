"""Read listening history from Tautulli's SQLite database (``tautulli.db``)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from ..models import Play, User, clamp_played, pick_artist
from .base import Source
from .sqlite_util import require_tables, snapshot, table_columns

_GENRE_SPLIT = re.compile(r"\s*;\s*")


def split_genres(raw: Optional[str]) -> tuple:
    if not raw:
        return ()
    return tuple(g for g in _GENRE_SPLIT.split(raw) if g)


class TautulliDBSource(Source):
    name = "tautulli-db"

    def __init__(self, db_path: str, artwork=None, plex_db: Optional[str] = None) -> None:
        self.db_path = db_path
        self._artwork = artwork
        self.plex_db = plex_db  # optional: fill in missing genres from a Plex DB
        self._plex_genres: Optional[Dict[str, tuple]] = None

    def artwork(self):
        return self._artwork

    def list_users(self) -> List[User]:
        with snapshot(self.db_path) as conn:
            require_tables(conn, ["session_history", "users"], "Tautulli")
            cols = table_columns(conn, "users")
            name_expr = (
                "COALESCE(NULLIF(u.friendly_name, ''), u.username)"
                if "friendly_name" in cols
                else "u.username"
            )
            rows = conn.execute(
                f"""SELECT u.user_id AS id, {name_expr} AS name, COUNT(h.id) AS n
                    FROM users u JOIN session_history h
                      ON h.user_id = u.user_id AND h.media_type = 'track'
                    WHERE u.user_id > 0 GROUP BY u.user_id ORDER BY n DESC"""
            ).fetchall()
        return [User(str(r["id"]), r["name"] or f"user-{r['id']}") for r in rows]

    def fetch_plays(self, user: Optional[User]) -> List[Play]:
        with snapshot(self.db_path) as conn:
            require_tables(conn, ["session_history", "session_history_metadata"], "Tautulli")
            query = """
                SELECT h.id, h.reference_id, h.started, h.stopped, h.paused_counter,
                       h.rating_key, h.parent_rating_key, h.grandparent_rating_key,
                       m.title, m.parent_title, m.grandparent_title, m.original_title,
                       m.duration, m.genres, m.year, m.thumb, m.parent_thumb, m.grandparent_thumb
                FROM session_history h
                JOIN session_history_metadata m ON m.id = h.id
                WHERE h.media_type = 'track'"""
            args: list = []
            if user is not None:
                query += " AND h.user_id = ?"
                args.append(int(user.id))
            rows = conn.execute(query + " ORDER BY h.started, h.id", args).fetchall()

        # Tautulli splits a pause/resume of the same listen into several rows
        # that share a reference_id. Merge them back into a single play.
        groups: Dict[int, dict] = {}
        order: List[int] = []
        for r in rows:
            gid = r["reference_id"] or r["id"]
            listened = max(0, (r["stopped"] or r["started"]) - r["started"] - (r["paused_counter"] or 0))
            if gid in groups:
                groups[gid]["listened"] += listened
            else:
                groups[gid] = {"row": r, "listened": listened}
                order.append(gid)

        plays: List[Play] = []
        for gid in order:
            r, listened = groups[gid]["row"], groups[gid]["listened"]
            duration = r["duration"] or None
            plays.append(
                Play(
                    ts=int(r["started"]),
                    title=r["title"] or "Unknown Track",
                    artist=pick_artist(r["grandparent_title"], r["original_title"]),
                    album=r["parent_title"] or "Unknown Album",
                    played_ms=clamp_played(listened * 1000, duration),
                    duration_ms=duration,
                    genres=split_genres(r["genres"]),
                    year=r["year"] or None,
                    album_thumb=r["parent_thumb"] or r["thumb"] or None,
                    artist_thumb=r["grandparent_thumb"] or None,
                    track_ref=str(r["rating_key"]),
                    artist_ref=str(r["grandparent_rating_key"] or ""),
                    album_ref=str(r["parent_rating_key"] or ""),
                )
            )
        return plays

    def enrich(self, plays: List[Play]) -> None:
        """Tautulli often stores no genres for music; borrow them from a Plex DB if given."""
        if not self.plex_db or all(p.genres for p in plays):
            return
        if self._plex_genres is None:
            self._plex_genres = self._load_plex_genres()
        for p in plays:
            if not p.genres:
                for ref in (p.artist_ref, p.album_ref, p.track_ref):
                    if ref and ref in self._plex_genres:
                        p.genres = self._plex_genres[ref]
                        break

    def _load_plex_genres(self) -> Dict[str, tuple]:
        # Tautulli's rating_key is Plex's metadata_items.id.
        out: Dict[str, list] = {}
        with snapshot(self.plex_db) as conn:
            require_tables(conn, ["tags", "taggings"], "Plex library")
            for r in conn.execute(
                "SELECT tg.metadata_item_id AS item, t.tag AS tag FROM taggings tg "
                'JOIN tags t ON t.id = tg.tag_id WHERE t.tag_type = 1 ORDER BY tg."index"'
            ):
                if r["tag"]:
                    out.setdefault(str(r["item"]), []).append(r["tag"])
        return {k: tuple(v) for k, v in out.items()}
