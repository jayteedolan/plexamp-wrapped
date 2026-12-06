"""Read listening history from a Plex Media Server over its HTTP API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional

from ..http import HttpClient, SourceError
from ..models import Play, User, clamp_played, pick_artist
from .base import Source

PAGE_SIZE = 500
BATCH = 40
# Used until enrich() learns the real track length (and for plays we never enrich,
# which only matter for "first time you heard this artist" detection).
PLACEHOLDER_MS = 210_000


class PlexAPISource(Source):
    name = "plex-api"

    def __init__(self, url: str, token: str, verify: bool = True, artwork=None) -> None:
        self.http = HttpClient(
            url,
            headers={"X-Plex-Token": token, "Accept": "application/json"},
            verify=verify,
        )
        self._artwork = artwork

    def artwork(self):
        return self._artwork

    def _container(self, path: str, params: Optional[dict] = None, start: int = 0, size: int = PAGE_SIZE):
        p = dict(params or {})
        p["X-Plex-Container-Start"] = start
        p["X-Plex-Container-Size"] = size
        payload = self.http.get_json(path, p)
        return payload.get("MediaContainer", {}) if isinstance(payload, dict) else {}

    def list_users(self) -> List[User]:
        accounts = self._container("/accounts", size=1000).get("Account", [])
        return [
            User(str(a["id"]), a.get("name") or f"account-{a['id']}")
            for a in accounts
            if int(a.get("id") or 0) > 0
        ]

    def fetch_plays(self, user: Optional[User]) -> List[Play]:
        params: Dict[str, Any] = {"sort": "viewedAt:asc"}
        if user is not None:
            params["accountID"] = user.id
        plays: List[Play] = []
        offset = 0
        while True:
            mc = self._container("/status/sessions/history/all", params, start=offset)
            items = mc.get("Metadata", [])
            for it in items:
                if it.get("type") == "track" and it.get("viewedAt"):
                    plays.append(self._to_play(it))
            offset += len(items)
            if not items or offset >= int(mc.get("totalSize") or 0):
                break
        return plays

    @staticmethod
    def _to_play(it: Dict[str, Any]) -> Play:
        album_key, artist_key = it.get("parentRatingKey"), it.get("grandparentRatingKey")
        return Play(
            ts=int(it["viewedAt"]),
            title=it.get("title") or "Unknown Track",
            artist=pick_artist(it.get("grandparentTitle"), it.get("originalTitle")),
            album=it.get("parentTitle") or "Unknown Album",
            played_ms=PLACEHOLDER_MS,
            album_thumb=it.get("parentThumb")
            or (f"/library/metadata/{album_key}/thumb" if album_key else None),
            artist_thumb=it.get("grandparentThumb")
            or (f"/library/metadata/{artist_key}/thumb" if artist_key else None),
            track_ref=str(it["ratingKey"]) if it.get("ratingKey") else None,
            artist_ref=str(artist_key) if artist_key else None,
            album_ref=str(album_key) if album_key else None,
        )

    # ------------------------------------------------------------------ enrichment
    def _metadata(self, keys: Iterable[str]) -> Dict[str, Dict[str, Any]]:
        keys = sorted({k for k in keys if k})
        batches = [keys[i : i + BATCH] for i in range(0, len(keys), BATCH)]

        def fetch(batch: List[str]) -> Dict[str, Dict[str, Any]]:
            try:
                items = self._container("/library/metadata/" + ",".join(batch), size=len(batch)).get(
                    "Metadata", []
                )
            except SourceError:
                # One deleted item can fail the whole batch; retry individually.
                items = []
                for k in batch:
                    try:
                        items += self._container(f"/library/metadata/{k}", size=1).get("Metadata", [])
                    except SourceError:
                        continue
            return {str(i.get("ratingKey")): i for i in items}

        out: Dict[str, Dict[str, Any]] = {}
        if batches:
            with ThreadPoolExecutor(max_workers=4) as pool:
                for part in pool.map(fetch, batches):
                    out.update(part)
        return out

    def enrich(self, plays: List[Play]) -> None:
        tracks = self._metadata(p.track_ref for p in plays)
        artists = self._metadata(p.artist_ref for p in plays)
        albums = self._metadata({p.album_ref for p in plays if p.album_ref})

        def genres(md: Optional[dict]) -> tuple:
            return tuple(g["tag"] for g in (md or {}).get("Genre", []) if g.get("tag"))

        for p in plays:
            t = tracks.get(p.track_ref or "")
            if t and t.get("duration"):
                p.duration_ms = int(t["duration"])
                p.played_ms = clamp_played(p.duration_ms, p.duration_ms)
            if t and t.get("originalTitle"):
                p.artist = pick_artist(p.artist, t["originalTitle"])
            p.genres = (
                genres(artists.get(p.artist_ref or "")) or genres(albums.get(p.album_ref or "")) or genres(t)
            )
