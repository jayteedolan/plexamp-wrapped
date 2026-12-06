from datetime import date

import pytest
from conftest import make_play, ts

from plexamp_wrapped import stats
from plexamp_wrapped.models import Play

YEAR = (date(2026, 1, 1), date(2026, 12, 31))


def run(plays, **kw):
    return stats.compute(plays, user="u", start=YEAR[0], end=YEAR[1], tz=stats.get_tz("UTC"), **kw)


def test_empty_history():
    w = run([])
    assert w.total_plays == 0 and w.top_artists == [] and w.top_day is None


def test_totals_and_ranking():
    plays = (
        [make_play(title="A", artist="X")] * 3
        + [make_play(title="B", artist="Y")] * 2
        + [make_play(title="C", artist="Y", ms=300_000)]
    )
    w = run(plays)
    assert w.total_plays == 6
    assert w.total_minutes == pytest.approx(3 * 3 + 2 * 3 + 5)
    assert [r.name for r in w.top_artists] == ["Y", "X"]  # equal plays, Y wins on minutes
    assert [r.name for r in w.top_tracks][:2] == ["A", "B"]
    assert w.unique_artists == 2 and w.unique_tracks == 3


def test_rank_by_minutes():
    plays = [make_play(artist="Short", ms=60_000)] * 5 + [make_play(artist="Long", ms=600_000)] * 2
    assert run(plays).top_artists[0].name == "Short"
    assert run(plays, rank_by="minutes").top_artists[0].name == "Long"


def test_skips_are_ignored():
    plays = [make_play(ms=5_000, duration_ms=200_000), make_play(ms=45_000, duration_ms=200_000)]
    assert run(plays).total_plays == 1


def test_short_tracks_count_when_half_played():
    assert stats.filter_plays([make_play(ms=20_000, duration_ms=30_000)])  # 66% of a 30s track


def test_names_are_merged_case_insensitively():
    w = run([make_play(artist="Björk"), make_play(artist="björk "), make_play(artist="BJÖRK")])
    assert len(w.top_artists) == 1 and w.top_artists[0].plays == 3


def test_window_excludes_other_years():
    plays = [make_play(day=(2025, 12, 31)), make_play(day=(2026, 1, 1)), make_play(day=(2027, 1, 1))]
    assert run(plays).total_plays == 1


def test_timezone_changes_day_boundaries():
    p = Play(ts=ts(2026, 1, 1, 2), title="t", artist="a", album="b", played_ms=200_000)
    ny = stats.compute(
        [p], user="u", start=date(2025, 12, 31), end=date(2025, 12, 31), tz=stats.get_tz("America/New_York")
    )
    utc = stats.compute(
        [p], user="u", start=date(2025, 12, 31), end=date(2025, 12, 31), tz=stats.get_tz("UTC")
    )
    assert ny.total_plays == 1 and utc.total_plays == 0


def test_unknown_timezone():
    with pytest.raises(ValueError):
        stats.get_tz("Mars/Olympus")


def test_streak_and_active_days():
    days = [(2026, 3, d) for d in (1, 2, 3, 4)] + [(2026, 3, 10), (2026, 3, 11)]
    w = run([make_play(day=d) for d in days])
    assert w.active_days == 6
    assert w.longest_streak.days == 4
    assert w.longest_streak.start == date(2026, 3, 1) and w.longest_streak.end == date(2026, 3, 4)


def test_top_day_picks_most_minutes():
    plays = [make_play(day=(2026, 5, 1))] + [make_play(day=(2026, 5, 2), artist="Star")] * 4
    w = run(plays)
    assert w.top_day.day == date(2026, 5, 2) and w.top_day.top_artist == "Star" and w.top_day.plays == 4


def test_persona_by_hour():
    night = run([make_play(hour=23)] * 5 + [make_play(hour=3)] * 2)
    assert night.daypart == "night" and "Night Owl" in night.persona
    early = run([make_play(hour=6)] * 5)
    assert early.daypart == "early"


def test_listening_spans_hour_boundary():
    w = run([make_play(hour=12, ms=3_600_000)])
    assert sum(w.hourly_minutes) == pytest.approx(60.0, abs=0.2)
    p = Play(ts=ts(2026, 1, 1, 12, 50), title="t", artist="a", album="b", played_ms=20 * 60_000)
    h = run([p]).hourly_minutes
    assert h[12] == pytest.approx(10, abs=0.2) and h[13] == pytest.approx(10, abs=0.2)


def test_genre_split_sums_to_one():
    plays = [make_play(genres=("Rock", "Pop")), make_play(genres=("Rock",)), make_play()]
    g = run(plays).top_genres
    assert g[0].name == "Rock"
    assert sum(x.share for x in g) == pytest.approx(1.0)


def test_no_genres_gives_empty_list():
    assert run([make_play()]).top_genres == []


def test_new_artists_need_prior_history():
    first_year = run([make_play(artist="A"), make_play(artist="B")])
    assert first_year.new_artists is None  # nothing to compare with

    old = make_play(day=(2025, 1, 1), artist="Old")
    plays = [
        old,
        make_play(artist="Old"),
        make_play(artist="Fresh"),
        make_play(artist="Fresh"),
        make_play(artist="Fresh2"),
    ]
    w = run(plays)
    assert w.new_artists == 2
    assert w.top_new_artist.name == "Fresh"


def test_monthly_minutes_for_full_year():
    w = run([make_play(day=(2026, 2, 3), ms=60_000 * 4)])
    assert [m[0] for m in w.monthly_minutes][:3] == ["Jan", "Feb", "Mar"] and len(w.monthly_minutes) == 12
    assert w.monthly_minutes[1][1] == pytest.approx(4.0)


def test_custom_range_label():
    w = stats.compute(
        [make_play()], user="u", start=date(2026, 2, 1), end=date(2026, 4, 30), tz=stats.get_tz("UTC")
    )
    assert w.label == "2026-02-01 to 2026-04-30"


def test_end_before_start():
    with pytest.raises(ValueError):
        stats.compute([], user="u", start=date(2026, 2, 1), end=date(2026, 1, 1))


def test_to_dict_is_json_serialisable():
    import json

    json.dumps(run([make_play(genres=("Rock",))]).to_dict())


def test_canonical_name_is_most_common_spelling():
    w = run([make_play(artist="Daft Punk")] * 2 + [make_play(artist="daft punk")])
    assert w.top_artists[0].name == "Daft Punk"
