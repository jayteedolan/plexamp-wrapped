# Data sources: where to find things

## Tautulli (API)

- **URL**: where you open Tautulli in the browser, e.g. `http://localhost:8181` (include the web root if you set one,
  e.g. `http://host:8181/tautulli`).
- **API key**: Tautulli → Settings → Web Interface → *API Key*.

```bash
export TAUTULLI_URL=http://localhost:8181
export TAUTULLI_API_KEY=...
plexamp-wrapped users
```

The key is sent in the `X-Api-Key` header (Tautulli 2.18+). Older versions are detected automatically and fall back
to the `apikey` query parameter.

Only `track` history is read. Artwork is fetched through Tautulli's image proxy.

## Tautulli (database file)

`tautulli.db` lives in Tautulli's data folder, next to `config.ini` (for example `/opt/Tautulli/tautulli.db` on a
Linux package install, `/config/tautulli.db` in most Docker images).

```bash
plexamp-wrapped generate --tautulli-db /opt/Tautulli/tautulli.db -u alice
```

Tautulli frequently records **no genres for music**. To get the genre cards, also pass `--plex-db`
(genres are looked up in your Plex library by rating key).

## Plex server (API)

- **URL**: e.g. `http://localhost:32400`
- **Token**: see Plex's article
  [Finding an authentication token (X-Plex-Token)](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/).
  Use the server owner's token to see every user's history.

```bash
export PLEX_URL=http://localhost:32400 PLEX_TOKEN=...
plexamp-wrapped users
```

The tool reads `/status/sessions/history/all` and then batches `/library/metadata/...` lookups for track lengths and genres.

## Plex (database file)

The library database is `com.plexapp.plugins.library.db`, in `Plug-in Support/Databases` inside the server's data folder:

| Platform | Default location |
| --- | --- |
| Linux (package) | `/var/lib/plexmediaserver/Library/Application Support/Plex Media Server/Plug-in Support/Databases/` |
| macOS | `~/Library/Application Support/Plex Media Server/Plug-in Support/Databases/` |
| Windows | `%LOCALAPPDATA%\Plex Media Server\Plug-in Support\Databases\` |
| Docker | `<your /config mount>/Library/Application Support/Plex Media Server/Plug-in Support/Databases/` |

```bash
plexamp-wrapped generate --plex-db ".../com.plexapp.plugins.library.db" -u alice
```

Notes:

- It is safe to point at the live file: the tool copies it (and its `-wal` file) to a temporary folder and reads the copy.
- The files are usually owned by the `plex` user. If you get *permission denied*, read it as that user or copy it.
- The database stores *that* a track was played and when, not for how long, so each play counts as the full track length.
- Plex's own backups (`com.plexapp.plugins.library.db-YYYY-MM-DD`) work too, handy for a past year.
- Accounts are the local Plex account ids and names. `plexamp-wrapped users` shows them.

## Artwork with database sources

Databases do not contain image data. To get real covers, add credentials for a server that does:
`--plex-url/--plex-token` or `--tautulli-url/--tautulli-api-key`. Images are cached in
`~/.cache/plexamp-wrapped/artwork` (override with `--cache-dir`, disable with `--no-cache`).
