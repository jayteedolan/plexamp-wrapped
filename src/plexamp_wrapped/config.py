"""Settings: command line > environment variables > config file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from .http import SourceError

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

DEFAULT_CONFIG_PATHS = [
    Path("plexamp-wrapped.toml"),
    Path("~/.config/plexamp-wrapped/config.toml").expanduser(),
]

SOURCES = ("tautulli-api", "tautulli-db", "plex-api", "plex-db")


@dataclass
class Settings:
    source: Optional[str] = None
    tautulli_url: Optional[str] = None
    tautulli_api_key: Optional[str] = None
    tautulli_db: Optional[str] = None
    plex_url: Optional[str] = None
    plex_token: Optional[str] = None
    plex_db: Optional[str] = None
    insecure: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)  # remaining top-level file keys

    def infer_source(self) -> str:
        if self.source:
            return self.source
        if self.tautulli_url and self.tautulli_api_key:
            return "tautulli-api"
        if self.tautulli_db:
            return "tautulli-db"
        if self.plex_url and self.plex_token:
            return "plex-api"
        if self.plex_db:
            return "plex-db"
        raise SourceError(
            "No data source configured. Provide one of:\n"
            "  --tautulli-url + --tautulli-api-key   (or TAUTULLI_URL / TAUTULLI_API_KEY)\n"
            "  --tautulli-db PATH\n"
            "  --plex-url + --plex-token             (or PLEX_URL / PLEX_TOKEN)\n"
            "  --plex-db PATH\n"
            "or put them in a config file (see config.example.toml). Try `plexamp-wrapped demo` "
            "to see sample output."
        )


def find_config(explicit: Optional[str]) -> Optional[Path]:
    explicit = explicit or os.environ.get("PLEXAMP_WRAPPED_CONFIG")
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise SourceError(f"Config file not found: {p}")
        return p
    for p in DEFAULT_CONFIG_PATHS:
        if p.is_file():
            return p
    return None


def load_file(path: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        return {}
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise SourceError(f"Could not parse {path}: {exc}") from exc


def _pick(*values):
    for v in values:
        if v not in (None, ""):
            return v
    return None


def resolve(args, file_cfg: Dict[str, Any], env: Optional[Dict[str, str]] = None) -> Settings:
    """Merge settings. ``args`` is an argparse namespace whose unset values are ``None``."""
    env = os.environ if env is None else env
    t = file_cfg.get("tautulli", {}) or {}
    p = file_cfg.get("plex", {}) or {}
    g = lambda name: getattr(args, name, None)  # noqa: E731
    s = Settings(
        source=_pick(g("source"), file_cfg.get("source")),
        tautulli_url=_pick(g("tautulli_url"), env.get("TAUTULLI_URL"), t.get("url")),
        tautulli_api_key=_pick(g("tautulli_api_key"), env.get("TAUTULLI_API_KEY"), t.get("api_key")),
        tautulli_db=_pick(g("tautulli_db"), t.get("db")),
        plex_url=_pick(g("plex_url"), env.get("PLEX_URL"), p.get("url")),
        plex_token=_pick(g("plex_token"), env.get("PLEX_TOKEN"), p.get("token")),
        plex_db=_pick(g("plex_db"), p.get("db")),
        insecure=bool(_pick(g("insecure") or None, file_cfg.get("insecure"), False)),
        extra={k: v for k, v in file_cfg.items() if k not in ("tautulli", "plex")},
    )
    if s.source and s.source not in SOURCES:
        raise SourceError(f"Unknown source {s.source!r}. Choose from: {', '.join(SOURCES)}")
    return s
