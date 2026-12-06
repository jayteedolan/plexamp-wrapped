from datetime import date

import pytest

from plexamp_wrapped import stats
from plexamp_wrapped.http import SourceError
from plexamp_wrapped.models import User
from plexamp_wrapped.sources import PlexDBSource, TautulliDBSource
from plexamp_wrapped.sources.tautulli_db import split_genres


class TestPlexDB:
    def test_users_sorted_by_plays_and_exclude_empty(self, plex_db):
        users = PlexDBSource(plex_db).list_users()
        assert [(u.id, u.name) for u in users] == [("1", "alice"), ("2", "bob")]

    def test_fetch_filters_user_and_media_type(self, plex_db):
        plays = PlexDBSource(plex_db).fetch_plays(User("1", "alice"))
        assert len(plays) == 6  # no movie, no bob
        assert [p.ts for p in plays] == sorted(p.ts for p in plays)

    def test_all_users(self, plex_db):
        assert len(PlexDBSource(plex_db).fetch_plays(None)) == 7

    def test_duration_genres_and_art(self, plex_db):
        play = PlexDBSource(plex_db).fetch_plays(User("1", "alice"))[0]
        assert play.title == "Transit" and play.duration_ms == 200_000 and play.played_ms == 200_000
        assert play.genres == ("Synthwave", "Electronic")  # artist-level, tag_type 1 only
        assert play.artist_thumb == "/library/metadata/1/thumb"
        assert play.album_thumb == "/library/metadata/2/thumb"

    def test_album_genre_fallback_and_compilation_artist(self, plex_db):
        plays = {p.title: p for p in PlexDBSource(plex_db).fetch_plays(User("1", "alice"))}
        banger = plays["Banger"]
        assert banger.artist == "Real Performer"  # not "Various Artists"
        assert banger.genres == ("Pop",)  # artist has none, album does

    def test_deleted_tracks_get_median_duration(self, plex_db):
        plays = {p.title: p for p in PlexDBSource(plex_db).fetch_plays(User("1", "alice"))}
        ghost = plays["Vanished"]
        assert ghost.duration_ms is None and ghost.played_ms > 0 and ghost.genres == ()

    def test_end_to_end_stats(self, plex_db):
        plays = PlexDBSource(plex_db).fetch_plays(User("1", "alice"))
        w = stats.compute(
            plays, user="alice", start=date(2026, 1, 1), end=date(2026, 12, 31), tz=stats.get_tz("UTC")
        )
        assert w.top_tracks[0].name == "Transit" and w.top_tracks[0].plays == 2
        assert w.new_artists is None or w.new_artists >= 0

    def test_missing_file(self, tmp_path):
        with pytest.raises(SourceError, match="not found"):
            PlexDBSource(str(tmp_path / "nope.db")).list_users()

    def test_not_a_sqlite_file(self, tmp_path):
        bad = tmp_path / "bad.db"
        bad.write_text("this is not sqlite")
        with pytest.raises(SourceError):
            PlexDBSource(str(bad)).list_users()

    def test_wrong_kind_of_database(self, tautulli_db):
        with pytest.raises(SourceError, match="does not look like"):
            PlexDBSource(tautulli_db).list_users()

    def test_original_file_is_untouched(self, plex_db):
        import hashlib
        import pathlib

        before = hashlib.sha1(pathlib.Path(plex_db).read_bytes()).hexdigest()
        PlexDBSource(plex_db).fetch_plays(None)
        assert hashlib.sha1(pathlib.Path(plex_db).read_bytes()).hexdigest() == before
        assert not list(pathlib.Path(plex_db).parent.glob("*-wal"))


class TestTautulliDB:
    def test_users(self, tautulli_db):
        users = TautulliDBSource(tautulli_db).list_users()
        assert {(u.id, u.name) for u in users} == {("100", "Alice A"), ("200", "bob")}  # no "Local"

    def test_resumed_listens_are_merged(self, tautulli_db):
        plays = TautulliDBSource(tautulli_db).fetch_plays(User("100", "Alice A"))
        titles = [p.title for p in plays]
        assert titles.count("Glass") == 1
        glass = next(p for p in plays if p.title == "Glass")
        assert glass.played_ms == (60 + 90) * 1000  # 100s span minus 10s paused, plus 60s
        assert glass.duration_ms == 150_000

    def test_clamped_to_duration_and_media_filter(self, tautulli_db):
        plays = TautulliDBSource(tautulli_db).fetch_plays(None)
        assert all(p.title != "Film" for p in plays)
        assert all(p.played_ms <= (p.duration_ms or 10**9) for p in plays)

    def test_skip_filtered_by_stats(self, tautulli_db):
        plays = TautulliDBSource(tautulli_db).fetch_plays(User("100", "Alice A"))
        assert len(stats.filter_plays(plays)) == len(plays) - 1

    def test_genres_and_thumbs(self, tautulli_db):
        p = TautulliDBSource(tautulli_db).fetch_plays(User("100", "x"))[0]
        assert p.genres == ("Synthwave", "Electronic")
        assert p.artist_thumb == "/library/metadata/31/thumb/1"

    def test_compilation_uses_original_title(self, tautulli_db):
        p = TautulliDBSource(tautulli_db).fetch_plays(User("200", "bob"))[0]
        assert p.artist == "Real Performer"

    def test_genres_borrowed_from_plex_db(self, tautulli_db, plex_db):
        src = TautulliDBSource(tautulli_db, plex_db=plex_db)
        plays = src.fetch_plays(User("200", "bob"))
        assert plays[0].genres == ()
        # rating keys of the fixture don't exist in the Plex fixture -> still empty, no crash
        src.enrich(plays)
        assert plays[0].genres == ()


@pytest.mark.parametrize(
    "raw,expected", [("", ()), (None, ()), ("Rock", ("Rock",)), ("Pop/Rock; R&B", ("Pop/Rock", "R&B"))]
)
def test_split_genres(raw, expected):
    assert split_genres(raw) == expected
