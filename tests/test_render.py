from datetime import date

import pytest
from conftest import make_play
from PIL import Image

from plexamp_wrapped import stats
from plexamp_wrapped.demo import DemoSource
from plexamp_wrapped.render import CARD_NAMES, THEMES, fonts, render_cards
from plexamp_wrapped.render.themes import get_theme


def _wrapped(plays, **kw):
    return stats.compute(
        plays,
        user=kw.pop("user", "Tester"),
        start=date(2026, 1, 1),
        end=date(2026, 12, 31),
        tz=stats.get_tz("UTC"),
        **kw,
    )


@pytest.fixture(scope="module")
def demo_wrapped():
    return _wrapped(DemoSource(2026).fetch_plays(None))


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_renders(tmp_path, demo_wrapped, theme):
    # Full set for the default theme; a representative subset for the rest (rendering is slow on CI).
    only = None if theme == "plex" else ["cover", "top-artists", "personality", "summary"]
    paths = render_cards(demo_wrapped, tmp_path, theme=theme, only=only)
    names = [p.name.split("-", 1)[1][:-4] for p in paths]
    assert names == (CARD_NAMES if only is None else only)
    for p in paths:
        assert Image.open(p).size == (1080, 1920)


def test_unknown_theme():
    with pytest.raises(ValueError):
        get_theme("neon-bubblegum")


def test_minimal_data_skips_inapplicable_cards(tmp_path):
    w = _wrapped([make_play()])
    names = [p.name for p in render_cards(w, tmp_path)]
    assert not any("genres" in n or "months" in n for n in names)  # no genres, only one month with data
    assert any("summary" in n for n in names)


def test_nasty_text_does_not_crash(tmp_path):
    long = "An Absurdly Long Artist Name That Goes On And On Forever And Ever " * 3
    plays = [
        make_play(title=long, artist=long, album=long, genres=(long, "Pop")),
        make_play(title="日本語のタイトル", artist="Ленинград", album="🔥🔥🔥", genres=("Ünïcödé",)),
        make_play(title="", artist="", album=""),
        make_play(title="Supercalifragilisticexpialidocious" * 4, artist="X" * 200, album="Y"),
    ] * 3
    w = _wrapped(plays, user="Ünï Çödé 🎧 " + "n" * 80)
    paths = render_cards(w, tmp_path)
    assert len(paths) >= 8


def test_only_filter_and_numbering(tmp_path, demo_wrapped):
    paths = render_cards(demo_wrapped, tmp_path, only=["summary", "minutes"])
    assert [p.name for p in paths] == ["01-minutes.png", "02-summary.png"]


def test_rendering_is_deterministic(tmp_path, demo_wrapped):
    a = render_cards(demo_wrapped, tmp_path / "a", only=["summary"])[0]
    b = render_cards(demo_wrapped, tmp_path / "b", only=["summary"])[0]
    assert a.read_bytes() == b.read_bytes()


class TestFonts:
    def test_latin_uses_bundled_font(self):
        runs = fonts.runs("Hello Björk", "bold", 40)
        assert len(runs) == 1 and "Poppins" in runs[0][1].path

    def test_unsupported_glyphs_dropped(self):
        assert "".join(t for t, _ in fonts.runs("a\U0001f525b", "bold", 40)).replace(" ", "") in (
            "ab",
            "a🔥b",
        )

    def test_ellipsize_and_wrap_respect_width(self):
        t = fonts.ellipsize("word " * 50, "bold", 40, 300)
        assert fonts.text_width(t, "bold", 40) <= 300 and t.endswith("…")
        for line in fonts.wrap("alpha beta gamma delta epsilon zeta eta theta", "bold", 40, 300, 3):
            assert fonts.text_width(line, "bold", 40) <= 300

    def test_fit_size(self):
        assert fonts.fit_size("x" * 100, "bold", 100, 200, 30) == 30
        assert fonts.fit_size("x", "bold", 100, 500, 30) == 100
