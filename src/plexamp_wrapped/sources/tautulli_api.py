"""Read listening history from a running Tautulli instance via its HTTP API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from ..http import HttpClient, SourceError
from ..models import Play, User, clamp_played, pick_artist
from .base import Source

PAGE_SIZE = 1000


class TautulliAPISource(Source):
    name = "tautulli-api"

    def __init__(self, url: str, api_key: str, verify: bool = True, artwork=None) -> None:
        self.http = HttpClient(url.rstrip("/") + "/api/v2", headers={"X-Api-Key": api_key}, verify=verify)
        self._api_key = api_key
        self._use_param = False  # Tautulli < 2.18 only accepts ?apikey=
        self._artwork = artwork

    def artwork(self):
        return self._artwork

    # ------------------------------------------------------------------ plumbing
    def _call(self, cmd: str, **params: Any) -> Any:
        query = {"cmd": cmd, **{k: v for k, v in params.items() if v is not None}}
        if self._use_param:
            query["apikey"] = self._api_key
        payload = self.http.get_json("", query)
        resp = payload.get("response", {}) if isinstance(payload, dict) else {}
        if resp.get("result") != "success":
            msg = str(resp.get("message") or "unknown error")
            if "apikey" in msg.lower() and not self._use_param and "invalid" not in msg.lower():
                self._use_param = True  # older Tautulli: retry with the query parameter
                return self._call(cmd, **params)
            raise SourceError(f"Tautulli error for '{cmd}': {msg}")
        return resp.get("data")

    # ------------------------------------------------------------------ Source API
    def list_users(self) -> List[User]:
        data = self._call("get_user_names") or []
        return [
            User(str(u["user_id"]), u.get("friendly_name") or str(u["user_id"]))
            for u in data
            if int(u.get("user_id") or 0) > 0
        ]

    def fetch_plays(self, user: Optional[User]) -> List[Play]:
        plays: List[Play] = []
        offset = 0
        while True:
            data = (
                self._call(
                    "get_history",
                    media_type="track",
                    user_id=user.id if user else None,
                    grouping=1,
                    include_activity=0,
                    order_column="date",
                    order_dir="asc",
                    start=offset,
                    length=PAGE_SIZE,
                )
                or {}
            )
            rows = data.get("data", [])
            for r in rows:
                plays.append(self._to_play(r))
            offset += len(rows)
            if not rows or offset >= int(data.get("recordsFiltered") or 0):
                break
        return plays

    @staticmethod
    def _to_play(r: Dict[str, Any]) -> Play:
        started = int(r.get("started") or r.get("date") or 0)
        stopped = int(r.get("stopped") or started)
        listened = r.get("play_duration")
        if listened is None:
            listened = max(0, stopped - started - int(r.get("paused_counter") or 0))
        album_key, artist_key = r.get("parent_rating_key"), r.get("grandparent_rating_key")
        return Play(
            ts=started,
            title=r.get("title") or "Unknown Track",
            artist=pick_artist(r.get("grandparent_title"), r.get("original_title")),
            album=r.get("parent_title") or "Unknown Album",
            played_ms=clamp_played(int(listened) * 1000),
            year=r.get("year") or None,
            album_thumb=f"/library/metadata/{album_key}/thumb" if album_key else None,
            artist_thumb=f"/library/metadata/{artist_key}/thumb" if artist_key else None,
            track_ref=str(r["rating_key"]) if r.get("rating_key") else None,
            artist_ref=str(artist_key) if artist_key else None,
            album_ref=str(album_key) if album_key else None,
        )

    def enrich(self, plays: List[Play]) -> None:
        """Look up genres (artist first, then album) for every artist in ``plays``."""
        refs = {p.artist_ref for p in plays if p.artist_ref}
        genres = self._genres_for(refs)
        missing_albums = {p.album_ref for p in plays if p.album_ref and not genres.get(p.artist_ref or "")}
        album_genres = self._genres_for(missing_albums)
        for p in plays:
            p.genres = genres.get(p.artist_ref or "") or album_genres.get(p.album_ref or "") or ()

    def _genres_for(self, refs) -> Dict[str, tuple]:
        def one(ref: str):
            try:
                md = self._call("get_metadata", rating_key=ref) or {}
            except SourceError:
                return ref, ()
            return ref, tuple(g for g in (md.get("genres") or []) if g)

        refs = sorted(r for r in refs if r)
        if not refs:
            return {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            return dict(pool.map(one, refs))
