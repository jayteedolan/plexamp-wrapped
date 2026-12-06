# Contributing

Thanks for helping! Bug reports, new themes, new cards and fixes for odd Plex/Tautulli setups are all welcome.

## Development setup

```bash
git clone https://github.com/jayteedolan/plexamp-wrapped && cd plexamp-wrapped
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest            # unit tests; no Plex/Tautulli needed
ruff check src tests && ruff format src tests
plexamp-wrapped demo -o /tmp/demo   # eyeball the cards
```

## Layout

| Path | What lives there |
| --- | --- |
| `src/plexamp_wrapped/sources/` | One module per data source; each returns normalised `Play` objects (`models.py`). |
| `src/plexamp_wrapped/stats.py` | Pure functions turning plays into a `Wrapped` summary. No I/O. |
| `src/plexamp_wrapped/render/` | `themes.py` (colours), `draw.py` (primitives), `fonts.py` (font fallback), `cards.py` (layouts). |
| `src/plexamp_wrapped/cli.py`, `config.py` | Command line and settings. |
| `tests/` | Synthetic SQLite databases and fake HTTP servers; never commit real listening data. |

## Adding things

- **A theme**: add a list of five `Page`s to `THEMES` in `render/themes.py`. Check text contrast on every page.
- **A card**: write `card_xxx(ctx) -> Image` in `render/cards.py` and register it in `CARDS` with a predicate that
  says when there is enough data to show it.
- **A data source**: subclass `sources.base.Source` (`list_users`, `fetch_plays`, optionally `enrich`/`artwork`),
  wire it into `cli.build_source`, and add tests using a fixture database or the fake server in `tests/fake_servers.py`.

## Ground rules

- Test fixtures must be synthetic. Do not paste your own history, tokens or database files into issues or PRs
  (use `plexamp-wrapped generate ... ` output only after checking it for names you do not want public).
- Keep the tool offline-friendly: no telemetry, no calls to third-party services.
