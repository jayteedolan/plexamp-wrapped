"""Helpers for reading Plex / Tautulli SQLite databases safely."""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from ..http import SourceError


@contextmanager
def snapshot(path: str) -> Iterator[sqlite3.Connection]:
    """Open a throw-away copy of a live SQLite database.

    Plex and Tautulli keep their databases open in WAL mode. Copying the main
    file together with its ``-wal`` file gives a consistent, up-to-date view
    without ever opening (or locking) the original, so this tool cannot corrupt
    your server's database.
    """
    src = Path(path).expanduser()
    if not src.is_file():
        raise SourceError(f"Database file not found: {src}")
    tmpdir = Path(tempfile.mkdtemp(prefix="plexamp-wrapped-"))
    try:
        dst = tmpdir / "snapshot.db"
        try:
            shutil.copyfile(src, dst)
            wal = Path(str(src) + "-wal")
            if wal.is_file():
                shutil.copyfile(wal, Path(str(dst) + "-wal"))
        except PermissionError as exc:
            raise SourceError(
                f"Permission denied reading {src}. Run as a user that can read it, or copy "
                "the file(s) somewhere readable and point --db at the copy."
            ) from exc
        conn = sqlite3.connect(str(dst))
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.DatabaseError as exc:
            conn.close()
            raise SourceError(f"{src} is not a readable SQLite database: {exc}") from exc
        try:
            yield conn
        finally:
            conn.close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def table_columns(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def require_tables(conn: sqlite3.Connection, tables, what: str) -> None:
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = [t for t in tables if t not in have]
    if missing:
        raise SourceError(
            f"This does not look like a {what} database (missing table(s): {', '.join(missing)})."
        )
