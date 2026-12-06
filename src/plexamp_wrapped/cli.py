"""Command line interface."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from . import __version__, config, stats
from .artwork import CachedArtwork, PlexArtwork, TautulliArtwork
from .demo import DemoSource
from .http import SourceError
from .models import User
from .render import CARD_NAMES, DEFAULT_THEME, THEMES, render_cards
from .sources import PlexAPISource, PlexDBSource, TautulliAPISource, TautulliDBSource
from .sources.base import Source


def log(msg: str = "", quiet: bool = False) -> None:
    if not quiet:
        print(msg, file=sys.stderr)


# --------------------------------------------------------------------------- parsing


def _add_source_options(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group(
        "data source",
        "Pick one. Secrets are best supplied via environment variables or a config file "
        "(command line arguments are visible to other users in `ps`).",
    )
    g.add_argument(
        "--config",
        metavar="FILE",
        help="TOML config file (default: ./plexamp-wrapped.toml or ~/.config/plexamp-wrapped/config.toml)",
    )
    g.add_argument(
        "--source", choices=config.SOURCES, help="data source (inferred from the options below if omitted)"
    )
    g.add_argument(
        "--tautulli-url",
        metavar="URL",
        help="Tautulli base URL, e.g. http://localhost:8181 [env TAUTULLI_URL]",
    )
    g.add_argument("--tautulli-api-key", metavar="KEY", help="Tautulli API key [env TAUTULLI_API_KEY]")
    g.add_argument("--tautulli-db", metavar="PATH", help="path to tautulli.db")
    g.add_argument(
        "--plex-url", metavar="URL", help="Plex server URL, e.g. http://localhost:32400 [env PLEX_URL]"
    )
    g.add_argument("--plex-token", metavar="TOKEN", help="Plex token [env PLEX_TOKEN]")
    g.add_argument("--plex-db", metavar="PATH", help="path to com.plexapp.plugins.library.db")
    g.add_argument(
        "--insecure",
        action="store_true",
        default=None,
        help="do not verify HTTPS certificates (self-signed servers)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plexamp-wrapped",
        description="Create Spotify/Apple Music style 'Wrapped' images from your Plex or Tautulli listening history.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="{generate,users,demo}")

    gen = sub.add_parser(
        "generate",
        help="create the Wrapped images",
        description="Create Wrapped images for one or more users.",
    )
    _add_source_options(gen)
    who = gen.add_argument_group("who and when")
    who.add_argument(
        "-u", "--user", metavar="NAME_OR_ID", help="account to report on (see `plexamp-wrapped users`)"
    )
    who.add_argument(
        "--all-users",
        action="store_true",
        default=None,
        help="generate for every account that has music plays",
    )
    who.add_argument("--year", type=int, help="calendar year to report on (default: current year)")
    who.add_argument("--start", metavar="YYYY-MM-DD", help="custom range start (use with --end)")
    who.add_argument("--end", metavar="YYYY-MM-DD", help="custom range end, inclusive (use with --start)")
    who.add_argument(
        "--timezone",
        metavar="TZ",
        help="IANA timezone for day/hour boundaries, e.g. Europe/Paris (default: system)",
    )
    out = gen.add_argument_group("output")
    out.add_argument("-o", "--out", metavar="DIR", help="output directory (default: ./wrapped)")
    out.add_argument("--theme", choices=sorted(THEMES), help=f"colour theme (default: {DEFAULT_THEME})")
    out.add_argument("--cards", metavar="LIST", help=f"comma separated subset of: {', '.join(CARD_NAMES)}")
    out.add_argument(
        "--top", type=int, metavar="N", help="how many items to keep per chart in the JSON (default 10)"
    )
    out.add_argument(
        "--rank-by",
        choices=["plays", "minutes"],
        help="rank charts by play count or listening time (default: plays)",
    )
    out.add_argument(
        "--min-play-seconds",
        type=float,
        metavar="S",
        help="ignore plays shorter than this, like skips (default: 30)",
    )
    art = gen.add_argument_group("artwork")
    art.add_argument(
        "--no-artwork",
        action="store_true",
        default=None,
        help="skip downloading album/artist art (uses generated covers)",
    )
    art.add_argument("--cache-dir", metavar="DIR", help="artwork cache directory")
    art.add_argument("--no-cache", action="store_true", default=None, help="do not cache artwork on disk")
    gen.add_argument("-q", "--quiet", action="store_true", help="only print errors and output paths")

    us = sub.add_parser("users", help="list the accounts available in a data source")
    _add_source_options(us)

    demo = sub.add_parser("demo", help="generate sample images from fictional data (no server needed)")
    demo.add_argument("--year", type=int, help="year to show (default: current year)")
    demo.add_argument("--theme", choices=sorted(THEMES), default=DEFAULT_THEME)
    demo.add_argument("-o", "--out", metavar="DIR", default="wrapped-demo")
    demo.add_argument("--cards", metavar="LIST")
    return parser


# --------------------------------------------------------------------------- helpers


def slug(text: str) -> str:
    s = re.sub(r"[^\w.-]+", "-", text, flags=re.UNICODE).strip("-._")
    return s.lower() or "user"


def parse_date(text: str, what: str) -> date:
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{what} must look like YYYY-MM-DD, got {text!r}") from None


def resolve_period(
    year: Optional[int], start: Optional[str], end: Optional[str], today: Optional[date] = None
):
    if (start or end) and year:
        raise ValueError("Use either --year or --start/--end, not both.")
    if bool(start) != bool(end):
        raise ValueError("--start and --end must be given together.")
    if start and end:
        s, e = parse_date(start, "--start"), parse_date(end, "--end")
        if e < s:
            raise ValueError("--end is before --start.")
        return s, e
    y = year or (today or date.today()).year
    if not 1990 <= y <= 2200:
        raise ValueError(f"Implausible year: {y}")
    return date(y, 1, 1), date(y, 12, 31)


def build_source(s: config.Settings, want_artwork: bool, cache_dir: Optional[str], use_cache: bool) -> Source:
    kind = s.infer_source()
    verify = not s.insecure

    artwork = None
    if want_artwork:
        provider = None
        if s.tautulli_url and s.tautulli_api_key:
            provider = TautulliArtwork(s.tautulli_url, s.tautulli_api_key, verify=verify)
        elif s.plex_url and s.plex_token:
            provider = PlexArtwork(s.plex_url, s.plex_token, verify=verify)
        if provider:
            artwork = CachedArtwork(provider, Path(cache_dir) if cache_dir else None, enabled=use_cache)

    def need(value: Optional[str], flag: str) -> str:
        if not value:
            raise SourceError(f"Source '{kind}' needs {flag}.")
        return value

    if kind == "tautulli-api":
        return TautulliAPISource(
            need(s.tautulli_url, "--tautulli-url"),
            need(s.tautulli_api_key, "--tautulli-api-key"),
            verify=verify,
            artwork=artwork,
        )
    if kind == "tautulli-db":
        return TautulliDBSource(need(s.tautulli_db, "--tautulli-db"), artwork=artwork, plex_db=s.plex_db)
    if kind == "plex-api":
        return PlexAPISource(
            need(s.plex_url, "--plex-url"), need(s.plex_token, "--plex-token"), verify=verify, artwork=artwork
        )
    return PlexDBSource(need(s.plex_db, "--plex-db"), artwork=artwork)


def pick_users(users: List[User], wanted: Optional[str], all_users: bool) -> List[User]:
    if not users:
        raise SourceError("The data source reports no users with music history.")
    if all_users:
        return users
    if wanted:
        w = wanted.strip().casefold()
        exact = [u for u in users if u.id == wanted or u.name.casefold() == w]
        if len(exact) == 1:
            return exact
        partial = [u for u in users if w in u.name.casefold()]
        if len(partial) == 1:
            return partial
        names = ", ".join(f"{u.name} ({u.id})" for u in users)
        raise SourceError(
            f"User {wanted!r} {'is ambiguous' if len(partial) > 1 else 'not found'}. Available: {names}"
        )
    if len(users) == 1:
        return users
    names = "\n".join(f"  {u.name}  (id {u.id})" for u in users)
    raise SourceError(f"Several users found; choose one with --user or use --all-users:\n{names}")


def parse_cards(text: Optional[str]) -> Optional[List[str]]:
    """Parse and validate ``--cards`` up front, before any slow network/database work."""
    if not text:
        return None
    cards = [c.strip() for c in text.split(",") if c.strip()]
    unknown = [c for c in cards if c not in CARD_NAMES]
    if unknown:
        raise ValueError(f"Unknown card(s): {', '.join(unknown)}. Choose from: {', '.join(CARD_NAMES)}")
    return cards


# --------------------------------------------------------------------------- commands


def cmd_users(args) -> int:
    settings = config.resolve(args, config.load_file(config.find_config(args.config)))
    src = build_source(settings, False, None, False)
    try:
        users = src.list_users()
    finally:
        src.close()
    if not users:
        print("No users found.")
        return 0
    width = max(len(u.name) for u in users)
    print(f"{'NAME'.ljust(width)}  ID")
    for u in users:
        print(f"{u.name.ljust(width)}  {u.id}")
    return 0


def _generate_for(
    src, user: Optional[User], display: str, start: date, end: date, tz, opts, out_root: Path, artwork
) -> Optional[List[Path]]:
    q = opts["quiet"]
    log(f"Reading listening history for {display}…", q)
    plays = src.fetch_plays(user)
    if not plays:
        log(f"  no music plays found for {display}; skipping.", q)
        return None
    window = stats.filter_plays(stats.in_window(plays, start, end, tz), opts["min_play_seconds"])
    if not window:
        log(f"  {display} has no music plays between {start} and {end}; skipping.", q)
        return None
    log(f"  {len(window):,} plays in range; looking up genres…", q)
    src.enrich(window)
    wrapped = stats.compute(
        plays,
        user=display,
        start=start,
        end=end,
        tz=tz,
        rank_by=opts["rank_by"],
        top_n=opts["top"],
        min_played_seconds=opts["min_play_seconds"],
    )
    folder = out_root / f"{slug(display)}-{slug(wrapped.label)}"
    log(f"  rendering cards into {folder}…", q)
    paths = render_cards(wrapped, folder, theme=opts["theme"], artwork=artwork, only=opts["cards"])
    (folder / "wrapped.json").write_text(
        json.dumps(wrapped.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return paths


def cmd_generate(args) -> int:
    file_cfg = config.load_file(config.find_config(args.config))
    settings = config.resolve(args, file_cfg)
    extra = settings.extra

    def opt(name: str, default=None):
        v = getattr(args, name, None)
        return v if v is not None else extra.get(name, default)

    year, start_s, end_s = opt("year"), opt("start"), opt("end")
    start, end = resolve_period(year, start_s, end_s)
    tz = stats.get_tz(opt("timezone"))
    theme = opt("theme", DEFAULT_THEME)
    if theme not in THEMES:
        raise ValueError(f"Unknown theme {theme!r}. Choose from: {', '.join(sorted(THEMES))}")
    opts = {
        "quiet": args.quiet,
        "theme": theme,
        "rank_by": opt("rank_by", "plays"),
        "top": int(opt("top", 10)),
        "min_play_seconds": float(opt("min_play_seconds", 30)),
        "cards": parse_cards(opt("cards")),
    }
    out_root = Path(opt("out", "wrapped")).expanduser()
    want_art = not bool(opt("no_artwork", False))
    src = build_source(settings, want_art, opt("cache_dir"), not bool(opt("no_cache", False)))
    try:
        log(f"Source: {src.name}", args.quiet)
        users = pick_users(src.list_users(), opt("user"), bool(opt("all_users", False)))
        written = 0
        for user in users:
            display = user.name
            paths = _generate_for(src, user, display, start, end, tz, opts, out_root, src.artwork())
            for p in paths or []:
                print(p)
                written += 1
    finally:
        src.close()
    if written == 0:
        log("Nothing was generated.")
        return 2
    log(f"\nDone: {written} images. The '*-summary.png' card is the one made for sharing.", args.quiet)
    return 0


def cmd_demo(args) -> int:
    y = args.year or date.today().year
    src = DemoSource(y)
    user = src.list_users()[0]
    plays = src.fetch_plays(user)
    wrapped = stats.compute(plays, user=user.name, start=date(y, 1, 1), end=date(y, 12, 31))
    paths = render_cards(wrapped, Path(args.out), theme=args.theme, only=parse_cards(args.cards))
    for p in paths:
        print(p)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help(sys.stderr)
        return 2
    try:
        return {"generate": cmd_generate, "users": cmd_users, "demo": cmd_demo}[args.command](args)
    except (SourceError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
