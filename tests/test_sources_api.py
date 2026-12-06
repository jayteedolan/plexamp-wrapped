import fake_servers as fs
import pytest

from plexamp_wrapped.artwork import CachedArtwork, PlexArtwork, TautulliArtwork
from plexamp_wrapped.http import SourceError
from plexamp_wrapped.models import User
from plexamp_wrapped.sources import PlexAPISource, TautulliAPISource


class TestTautulliAPI:
    def test_users_skip_local(self):
        with fs.tautulli_server() as srv:
            users = TautulliAPISource(srv.url, "SECRETKEY").list_users()
        assert [(u.id, u.name) for u in users] == [("7", "Alice")]

    def test_key_sent_in_header_not_url(self):
        with fs.tautulli_server() as srv:
            TautulliAPISource(srv.url, "SECRETKEY").list_users()
        assert "apikey" not in srv.requests[0]["query"]
        assert srv.requests[0]["headers"]["X-Api-Key"] == "SECRETKEY"

    def test_falls_back_to_query_param_for_old_tautulli(self):
        with fs.tautulli_server(header_auth=False) as srv:
            users = TautulliAPISource(srv.url, "SECRETKEY").list_users()
        assert len(users) == 1

    def test_bad_key_raises_without_leaking_it(self):
        with fs.tautulli_server() as srv:
            with pytest.raises(SourceError) as e:
                TautulliAPISource(srv.url, "WRONG-KEY-123").list_users()
        assert "WRONG-KEY-123" not in str(e.value)

    def test_history_pagination(self, monkeypatch):
        monkeypatch.setattr("plexamp_wrapped.sources.tautulli_api.PAGE_SIZE", 3)
        with fs.tautulli_server() as srv:
            plays = TautulliAPISource(srv.url, "SECRETKEY").fetch_plays(User("7", "Alice"))
        assert len(plays) == 7
        history_calls = [r for r in srv.requests if r["query"].get("cmd") == "get_history"]
        assert len(history_calls) == 3
        assert (
            history_calls[0]["query"]["media_type"] == "track" and history_calls[0]["query"]["user_id"] == "7"
        )

    def test_play_fields_and_enrich(self):
        with fs.tautulli_server() as srv:
            src = TautulliAPISource(srv.url, "SECRETKEY")
            plays = src.fetch_plays(None)
            src.enrich(plays)
        p = plays[0]
        assert (p.artist, p.album, p.played_ms) == ("Band", "Album", 200_000)
        assert p.artist_thumb == "/library/metadata/10/thumb"
        assert p.genres == ("Synthwave", "Electronic")

    def test_unreachable(self):
        with pytest.raises(SourceError, match="Could not reach"):
            TautulliAPISource("http://127.0.0.1:9", "k").list_users()

    def test_artwork_via_proxy(self, tmp_path):
        with fs.tautulli_server() as srv:
            art = CachedArtwork(TautulliArtwork(srv.url, "SECRETKEY"), tmp_path)
            img = art.get("/library/metadata/10/thumb", 64)
            again = CachedArtwork(TautulliArtwork(srv.url, "SECRETKEY"), tmp_path).get(
                "/library/metadata/10/thumb", 64
            )
        assert img is not None and again is not None
        assert (
            len([r for r in srv.requests if r["query"].get("cmd") == "pms_image_proxy"]) == 1
        )  # second came from disk


class TestPlexAPI:
    def test_users(self):
        with fs.plex_server() as srv:
            assert [u.name for u in PlexAPISource(srv.url, "PLEXTOKEN").list_users()] == ["owner"]

    def test_history_only_tracks_and_paginates(self, monkeypatch):
        monkeypatch.setattr("plexamp_wrapped.sources.plex_api.PAGE_SIZE", 2)
        with fs.plex_server() as srv:
            plays = PlexAPISource(srv.url, "PLEXTOKEN").fetch_plays(User("1", "owner"))
        assert len(plays) == 5
        assert all(r["query"].get("accountID") == "1" for r in srv.requests if "history" in r["path"])

    def test_enrich_sets_duration_and_genres(self):
        with fs.plex_server() as srv:
            src = PlexAPISource(srv.url, "PLEXTOKEN")
            plays = src.fetch_plays(None)
            src.enrich(plays)
        assert all(p.duration_ms == 180_000 and p.played_ms == 180_000 for p in plays)
        assert plays[0].genres == ("Synthwave", "Electronic")

    def test_deleted_item_falls_back_to_individual_requests(self):
        with fs.plex_server() as srv:
            src = PlexAPISource(srv.url, "PLEXTOKEN")
            out = src._metadata(["1", "666", "2"])
        assert set(out) == {"1", "2"}

    def test_bad_token(self):
        with fs.plex_server() as srv:
            with pytest.raises(SourceError, match="rejected"):
                PlexAPISource(srv.url, "nope").list_users()

    def test_artwork(self, tmp_path):
        with fs.plex_server() as srv:
            img = CachedArtwork(PlexArtwork(srv.url, "PLEXTOKEN"), tmp_path).get(
                "/library/metadata/1/thumb", 64
            )
        assert img is not None and img.size == (64, 64)

    def test_artwork_failure_is_none(self, tmp_path):
        with fs.plex_server() as srv:
            assert CachedArtwork(PlexArtwork(srv.url, "bad"), tmp_path).get("/x", 64) is None
