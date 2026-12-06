"""Small, safe wrapper around ``requests`` used by the API based sources."""

from __future__ import annotations

from typing import Any, Dict, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__


class SourceError(Exception):
    """A problem talking to, or reading from, a data source (safe to show to users)."""


class HttpClient:
    """GET-only client that never leaks query strings (API keys) into errors."""

    def __init__(
        self,
        base_url: str,
        headers: Optional[Dict[str, str]] = None,
        verify: bool = True,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.verify = verify
        self.session.headers.update({"User-Agent": f"plexamp-wrapped/{__version__}", **(headers or {})})
        retry = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=(502, 503, 504),
            allowed_methods=("GET",),
        )
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        if not verify:
            try:
                import urllib3

                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            except Exception:  # pragma: no cover - cosmetic only
                pass

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> requests.Response:
        url = self.base_url + (path if path.startswith("/") else "/" + path)
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
        except requests.exceptions.SSLError as exc:
            raise SourceError(
                f"TLS verification failed for {self.base_url}. If the server uses a "
                "self-signed certificate, pass --insecure."
            ) from _scrub(exc)
        except requests.exceptions.RequestException as exc:
            raise SourceError(f"Could not reach {self.base_url} ({type(exc).__name__})") from _scrub(exc)
        if resp.status_code in (401, 403):
            raise SourceError(f"{self.base_url} rejected the credentials (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise SourceError(f"{self.base_url} returned HTTP {resp.status_code} for {path}.")
        return resp

    def get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        resp = self.get(path, params)
        try:
            return resp.json()
        except ValueError:
            raise SourceError(f"{self.base_url} did not return JSON for {path}.") from None


def _scrub(exc: Exception) -> Exception:
    """Return a stand-in exception without request details (URLs may contain tokens)."""
    return RuntimeError(type(exc).__name__)
