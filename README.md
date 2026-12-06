# plexamp-wrapped

**Your year in music, Spotify-Wrapped style, from your own Plex server.**
Point it at Plex or [Tautulli](https://tautulli.com) and get a set of share-ready story images:
minutes listened, top artists, songs, albums and genres, your listening personality, your biggest day, and
a single summary card made for posting.

![One summary card per theme](docs/images/themes.png)

<details>
<summary>More cards</summary>

![A selection of cards](docs/images/cards.png)

</details>

*(All images above are generated from fictional demo data: `plexamp-wrapped demo`.)*

## Features

- **Four data sources**: Tautulli API, Tautulli database, Plex server API, Plex database file. Use whichever you have.
- **The Spotify set**: minutes listened, top 5 artists / songs / albums / genres, time-of-day personality,
  listening style, biggest day, longest streak, new artists discovered, month by month, plus a one-image summary.
- **Real artwork** pulled from your server (album covers, artist photos), with handsome generated covers as a fallback.
- **Multi-user**: report on one person or everyone on the server (`--all-users`).
- **Private and offline-friendly**: nothing leaves your machine, database files are only read from a temporary copy.
- 1080×1920 PNGs, four themes, a JSON file of all the numbers, and no account or API key from any third party.

## Install

Requires Python 3.9+.

```bash
pipx install git+https://github.com/jayteedolan/plexamp-wrapped      # recommended
# or:  pip install git+https://github.com/jayteedolan/plexamp-wrapped
```

Try it without any server first:

```bash
plexamp-wrapped demo            # writes fictional example cards to ./wrapped-demo
```

## Quick start

Pick the line that matches what you have, then open the `*-summary.png`:

```bash
# Tautulli (best: knows how long you actually listened)
export TAUTULLI_URL=http://localhost:8181 TAUTULLI_API_KEY=xxxxxxxx
plexamp-wrapped users                    # who is in there?
plexamp-wrapped generate -u alice --year 2026

# Plex server directly
export PLEX_URL=http://localhost:32400 PLEX_TOKEN=xxxxxxxx
plexamp-wrapped generate -u alice

# A database file (no server needed; works on a copy so it's safe while Plex runs)
plexamp-wrapped generate --plex-db "/path/to/com.plexapp.plugins.library.db" -u alice
plexamp-wrapped generate --tautulli-db /path/to/tautulli.db -u alice

# Everyone on the server, in a custom colour theme
plexamp-wrapped generate --all-users --theme pop
```

Images land in `./wrapped/<user>-<year>/` (`01-cover.png`, `02-minutes.png`, … `10-summary.png`) along with
`wrapped.json`, the raw numbers behind them.

Where to find the database files, API key and Plex token: **[docs/sources.md](docs/sources.md)**.

### Config file

Put your settings in `plexamp-wrapped.toml` so you never type secrets on the command line. See
[`config.example.toml`](config.example.toml). Precedence is command line > environment variables > config file.

## Which data source should I use?

| Source | Needs | Listening time | Notes |
| --- | --- | --- | --- |
| `tautulli-api` | Tautulli URL + API key | Real play time (minus pauses) | Best data. History starts when Tautulli was installed. |
| `tautulli-db` | `tautulli.db` file | Real play time | Same data, offline. Genres need `--plex-db` too if Tautulli didn't record any. |
| `plex-api` | Plex URL + token | Full track length per play | Uses Plex's own history. Track details are fetched in batches, so big libraries take a bit longer. |
| `plex-db` | `com.plexapp.plugins.library.db` | Full track length per play | Fastest and fully offline. Deleted tracks are counted at your median track length. |

Plex only records a play once most of a track has been heard, so the Plex sources count each recorded play
as the full song. Tautulli logs every session, so skipped tracks are filtered out (see below).

Album/artist **artwork** needs a reachable server. If your history comes from a database file, also give a
`--plex-url/--plex-token` (or Tautulli URL + key) and the images are downloaded from there. Otherwise
placeholder covers are generated.

## Options

| Option | Meaning |
| --- | --- |
| `-u, --user` | Account name or id (`plexamp-wrapped users` lists them). Needed if there are several. |
| `--all-users` | One set of images per account with music plays. |
| `--year 2026` | Calendar year (default: this year). |
| `--start 2026-01-01 --end 2026-10-31` | Custom range instead of a year (like Spotify's cut-off). |
| `--timezone Europe/Paris` | Which clock decides "what day / what hour" (default: this computer's). |
| `--theme plex\|pop\|sunset\|mono` | Colours. |
| `--cards summary,top-artists` | Only render some cards: `cover, minutes, top-artists, top-songs, top-albums, top-genres, personality, top-day, months, summary`. |
| `--rank-by plays\|minutes` | How charts are ordered (default `plays`, ties broken by minutes). |
| `--min-play-seconds 30` | Plays shorter than this are skips and ignored. |
| `--no-artwork`, `--no-cache`, `--cache-dir` | Artwork behaviour (cached under `~/.cache/plexamp-wrapped`). |
| `--insecure` | Accept self-signed HTTPS certificates. |
| `-o, --out` | Output folder (default `./wrapped`). |

Run `plexamp-wrapped generate --help` for everything.

## How the numbers are worked out

- **A play** counts once you listened at least 30 seconds (or half of a track shorter than a minute). Tautulli's
  pause/resume splits of one listen are merged back into a single play.
- **Minutes listened** is the time actually played (Tautulli) or the track length of each recorded play (Plex).
- **Top artists / songs / albums** are ranked by plays, then minutes. Names are matched case-insensitively. Songs with
  the same title and artist on different albums count together. Compilation albums filed under "Various Artists"
  are credited to the real performer when Plex knows it.
- **Top genres** use the artist's genres (falling back to album, then track). A play is split evenly between its
  genres so the percentages add up to 100.
- **Listening personality** is the time of day (early bird, morning, afternoon, golden hour, night owl) in which you
  listened most; **listening style** (Replayer / Explorer / All-Rounder) comes from how often you repeat songs.
- **New artists** are those you played for the very first time inside the period. It is only shown when your
  history reaches back before the period starts, otherwise everything would be "new".
- **Day and hour boundaries** use your timezone (`--timezone`), including daylight saving time.

## Privacy & security

Everything runs locally and nothing is uploaded. Database files are copied to a temp folder and read from the copy,
so your live Plex/Tautulli database is never opened or modified. API keys and tokens are never written to the output
and are scrubbed from error messages. Prefer environment variables or a config file over command-line flags for
secrets (flags show up in `ps`). Remember the *images* show your top artists and songs: check before posting. The cards do not print your username.
See [SECURITY.md](SECURITY.md).

## Troubleshooting

- **"Permission denied" reading a database**: the file belongs to the `plex`/`tautulli` user. Run as a user that can
  read it (e.g. add yourself to the `plex` group), or copy the file (and its `-wal` companion if present) elsewhere.
- **No artwork**: pass a Plex URL + token or Tautulli URL + key (even with a database source). Use `--insecure`
  for self-signed HTTPS.
- **Japanese/Chinese/Korean names are missing**: the bundled font covers Latin scripts; other scripts are drawn from fonts
  found on your system (Noto Sans CJK, Arial Unicode, DejaVu, …). Install one, or point `PLEXAMP_WRAPPED_FONT` at any `.ttf/.otf/.ttc` file.
  Emoji are not drawn.
- **Wrong timezone / "biggest day" off by one**: set `--timezone`.
- **"Several users found"**: use `--user NAME` or `--all-users`.
- **Genres missing with a Tautulli database**: Tautulli often stores no music genres. Add `--plex-db`, or use an API source.

## Docker

```bash
docker build -t plexamp-wrapped .
docker run --rm -v "$PWD/wrapped:/data/wrapped" -e TAUTULLI_URL -e TAUTULLI_API_KEY \
  plexamp-wrapped generate -u alice --year 2026
```

## Development

```bash
pip install -e ".[dev]" && pytest && ruff check src tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Bundled font: [Poppins](https://fonts.google.com/specimen/Poppins)
(SIL Open Font License, see `src/plexamp_wrapped/assets/fonts/OFL.txt`).

## Disclaimer

Independent open-source project. Not affiliated with or endorsed by Plex, Plexamp, Tautulli, Spotify or Apple.
All names are trademarks of their owners; the demo data uses entirely fictional artists.

## License

[MIT](LICENSE)
