"""Fetching and caching of album / artist artwork."""

from __future__ import annotations

import hashlib
import io
import os
import sys
from pathlib import Path
from typing import Dict, Optional

from PIL import Image

from .http import HttpClient, SourceError


class ArtworkProvider:
    """Base class. ``ref`` is the opaque artwork reference carried by a Play."""

    #: Stable string identifying the server, used to namespace the disk cache.
    cache_id = "none"

    def fetch(self, ref: str, size: int) -> Optional[Image.Image]:
        raise NotImplementedError


def default_cache_dir() -> Path:
    if os.environ.get("XDG_CACHE_HOME"):
        base = Path(os.environ["XDG_CACHE_HOME"])
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path.home() / ".cache"
    return base / "plexamp-wrapped"


def _decode(data: bytes) -> Optional[Image.Image]:
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img.convert("RGB")
    except Exception:
        return None


class PlexArtwork(ArtworkProvider):
    """Loads artwork straight from a Plex Media Server."""

    def __init__(self, url: str, token: str, verify: bool = True) -> None:
        self.http = HttpClient(url, headers={"X-Plex-Token": token, "Accept": "image/*"}, verify=verify)
        self.cache_id = "plex:" + url.rstrip("/")

    def fetch(self, ref: str, size: int) -> Optional[Image.Image]:
        try:
            # The transcoder returns a right-sized image instead of a huge original.
            resp = self.http.get(
                "/photo/:/transcode",
                {"url": ref, "width": size, "height": size, "minSize": 1, "upscale": 1},
            )
            return _decode(resp.content)
        except SourceError:
            try:
                return _decode(self.http.get(ref).content)
            except SourceError:
                return None


class TautulliArtwork(ArtworkProvider):
    """Loads artwork via Tautulli's ``pms_image_proxy`` API command."""

    def __init__(self, url: str, api_key: str, verify: bool = True) -> None:
        self.http = HttpClient(url.rstrip("/") + "/api/v2", headers={"X-Api-Key": api_key}, verify=verify)
        self._api_key = api_key
        self._use_param = False
        self.cache_id = "tautulli:" + url.rstrip("/")

    def fetch(self, ref: str, size: int) -> Optional[Image.Image]:
        params = {"cmd": "pms_image_proxy", "img": ref, "width": size, "height": size, "fallback": "cover"}
        if self._use_param:
            params["apikey"] = self._api_key
        try:
            data = self.http.get("", params).content
        except SourceError:
            return None
        return _decode(data)


class CachedArtwork:
    """Memory + disk cache in front of a provider. Failures are cached in memory too."""

    def __init__(self, provider: ArtworkProvider, cache_dir: Optional[Path] = None, enabled: bool = True):
        self.provider = provider
        self.dir = Path(cache_dir) if cache_dir else default_cache_dir() / "artwork"
        self.enabled = enabled
        self._mem: Dict[tuple, Optional[Image.Image]] = {}

    def get(self, ref: Optional[str], size: int = 640) -> Optional[Image.Image]:
        if not ref:
            return None
        key = (ref, size)
        if key in self._mem:
            return self._mem[key]
        img = self._from_disk(ref, size)
        if img is None:
            img = self.provider.fetch(ref, size)
            if img is not None:
                self._to_disk(ref, size, img)
        self._mem[key] = img
        return img

    def prefetch(self, refs, size: int = 640, workers: int = 8) -> None:
        """Download several images concurrently so rendering never waits on the network."""
        from concurrent.futures import ThreadPoolExecutor

        todo = [r for r in dict.fromkeys(refs) if r and (r, size) not in self._mem]
        if len(todo) > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(lambda r: self.get(r, size), todo))

    def _path(self, ref: str, size: int) -> Path:
        digest = hashlib.sha1(f"{self.provider.cache_id}|{ref}|{size}".encode()).hexdigest()
        return self.dir / digest[:2] / f"{digest}.jpg"

    def _from_disk(self, ref: str, size: int) -> Optional[Image.Image]:
        if not self.enabled:
            return None
        path = self._path(ref, size)
        try:
            return _decode(path.read_bytes())
        except OSError:
            return None

    def _to_disk(self, ref: str, size: int, img: Image.Image) -> None:
        if not self.enabled:
            return
        path = self._path(ref, size)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            img.save(path, "JPEG", quality=90)
        except OSError:
            pass
