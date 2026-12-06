import json
from datetime import date

import fake_servers as fs
import pytest
from PIL import Image

from plexamp_wrapped import cli, config
from plexamp_wrapped.http import SourceError
from plexamp_wrapped.models import User


class TestPeriod:
    def test_defaults_to_current_year(self):
        assert cli.resolve_period(None, None, None, today=date(2026, 12, 6)) == (
            date(2026, 1, 1),
            date(2026, 12, 31),
        )

    def test_year(self):
        assert cli.resolve_period(2024, None, None) == (date(2024, 1, 1), date(2024, 12, 31))

    @pytest.mark.parametrize(
        "args",
        [
            (2024, "2024-01-01", "2024-02-01"),
            (None, "2024-01-01", None),
            (None, "2024-02-01", "2024-01-01"),
            (None, "nope", "2024-01-01"),
            (1800, None, None),
        ],
    )
    def test_invalid(self, args):
        with pytest.raises(ValueError):
            cli.resolve_period(*args)

    def test_custom_range(self):
        assert cli.resolve_period(None, "2026-03-01", "2026-03-31") == (date(2026, 3, 1), date(2026, 3, 31))


class TestPickUsers:
    users = [User("1", "Alice"), User("2", "Bob"), User("3", "Bobby")]

    def test_by_name_case_insensitive(self):
        assert cli.pick_users(self.users, "alice", False) == [self.users[0]]

    def test_by_id(self):
        assert cli.pick_users(self.users, "2", False) == [self.users[1]]

    def test_exact_beats_partial(self):
        assert cli.pick_users(self.users, "bob", False) == [self.users[1]]

    def test_ambiguous_partial(self):
        with pytest.raises(SourceError, match="ambiguous"):
            cli.pick_users(self.users, "ob", False)

    def test_not_found(self):
        with pytest.raises(SourceError, match="not found"):
            cli.pick_users(self.users, "zed", False)

    def test_needs_choice_when_several(self):
        with pytest.raises(SourceError, match="--user"):
            cli.pick_users(self.users, None, False)

    def test_single_user_is_automatic(self):
        assert cli.pick_users(self.users[:1], None, False) == self.users[:1]

    def test_all(self):
        assert cli.pick_users(self.users, None, True) == self.users


def test_slug():
    assert cli.slug("Alice A.") == "alice-a"
    assert cli.slug("../../etc/passwd") == "etc-passwd"
    assert cli.slug("???") == "user"


class TestConfig:
    def parse(self, argv, env=None, file_cfg=None):
        args = cli.build_parser().parse_args(argv)
        return config.resolve(args, file_cfg or {}, env or {})

    def test_precedence_cli_over_env_over_file(self):
        s = self.parse(
            ["users", "--tautulli-url", "http://cli"],
            env={"TAUTULLI_URL": "http://env", "TAUTULLI_API_KEY": "envkey"},
            file_cfg={"tautulli": {"url": "http://file", "api_key": "filekey"}},
        )
        assert s.tautulli_url == "http://cli" and s.tautulli_api_key == "envkey"

    def test_file_used_when_nothing_else(self):
        s = self.parse(["users"], file_cfg={"plex": {"db": "/x.db"}})
        assert s.infer_source() == "plex-db"

    @pytest.mark.parametrize(
        "kw,expected",
        [
            (dict(tautulli_url="u", tautulli_api_key="k", plex_db="p"), "tautulli-api"),
            (dict(tautulli_db="t", plex_db="p"), "tautulli-db"),
            (dict(plex_url="u", plex_token="t", plex_db="p"), "plex-api"),
            (dict(plex_db="p"), "plex-db"),
        ],
    )
    def test_inference_order(self, kw, expected):
        assert config.Settings(**kw).infer_source() == expected

    def test_nothing_configured(self):
        with pytest.raises(SourceError, match="No data source"):
            config.Settings().infer_source()

    def test_bad_source_in_file(self):
        with pytest.raises(SourceError):
            self.parse(["users"], file_cfg={"source": "carrier-pigeon"})

    def test_toml_file_roundtrip(self, tmp_path):
        f = tmp_path / "c.toml"
        f.write_text('user = "alice"\n[plex]\ndb = "/tmp/x.db"\n')
        cfg = config.load_file(f)
        assert cfg["plex"]["db"] == "/tmp/x.db" and cfg["user"] == "alice"

    def test_bad_toml(self, tmp_path):
        f = tmp_path / "c.toml"
        f.write_text("this = [ is not toml")
        with pytest.raises(SourceError):
            config.load_file(f)


class TestCommands:
    def test_demo(self, tmp_path, capsys):
        assert cli.main(["demo", "--year", "2026", "-o", str(tmp_path), "--cards", "summary,minutes"]) == 0
        files = sorted(p.name for p in tmp_path.iterdir())
        assert files == ["01-minutes.png", "02-summary.png"]
        assert Image.open(tmp_path / "02-summary.png").size == (1080, 1920)

    def test_generate_plex_db(self, plex_db, tmp_path, capsys):
        out = tmp_path / "out"
        rc = cli.main(
            [
                "generate",
                "--plex-db",
                plex_db,
                "-u",
                "alice",
                "--year",
                "2026",
                "--timezone",
                "UTC",
                "-o",
                str(out),
                "--no-artwork",
                "-q",
            ]
        )
        assert rc == 0
        folder = out / "alice-2026"
        data = json.loads((folder / "wrapped.json").read_text())
        assert data["user"] == "alice" and data["total_plays"] == 5
        assert data["top_tracks"][0]["name"] == "Transit"
        pngs = sorted(p.name for p in folder.glob("*.png"))
        assert "01-cover.png" in pngs and any(n.endswith("summary.png") for n in pngs)

    def test_generate_tautulli_db_all_users(self, tautulli_db, tmp_path):
        out = tmp_path / "o"
        assert (
            cli.main(
                [
                    "generate",
                    "--tautulli-db",
                    tautulli_db,
                    "--all-users",
                    "--year",
                    "2026",
                    "--timezone",
                    "UTC",
                    "-o",
                    str(out),
                    "--no-artwork",
                    "-q",
                    "--cards",
                    "summary",
                ]
            )
            == 0
        )
        assert sorted(p.name for p in out.iterdir()) == ["alice-a-2026", "bob-2026"]

    def test_generate_requires_user_when_several(self, plex_db, tmp_path, capsys):
        rc = cli.main(["generate", "--plex-db", plex_db, "-o", str(tmp_path), "--no-artwork"])
        assert rc == 1 and "--user" in capsys.readouterr().err

    def test_generate_nothing_in_range(self, plex_db, tmp_path):
        rc = cli.main(
            [
                "generate",
                "--plex-db",
                plex_db,
                "-u",
                "alice",
                "--year",
                "2010",
                "-o",
                str(tmp_path / "out"),
                "--no-artwork",
                "-q",
            ]
        )
        assert rc == 2 and not (tmp_path / "out").exists()

    def test_users_command(self, plex_db, capsys):
        assert cli.main(["users", "--plex-db", plex_db]) == 0
        out = capsys.readouterr().out
        assert "alice" in out and "bob" in out

    def test_no_source_configured(self, tmp_path, capsys, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("HOME", str(tmp_path))
        for v in ("TAUTULLI_URL", "TAUTULLI_API_KEY", "PLEX_URL", "PLEX_TOKEN", "PLEXAMP_WRAPPED_CONFIG"):
            monkeypatch.delenv(v, raising=False)
        assert cli.main(["users"]) == 1
        assert "No data source" in capsys.readouterr().err

    def test_bad_theme_and_cards(self, tmp_path, capsys):
        assert cli.main(["demo", "-o", str(tmp_path), "--cards", "bogus"]) == 1
        assert "Unknown card" in capsys.readouterr().err

    def test_generate_via_tautulli_api_with_artwork(self, tmp_path):
        with fs.tautulli_server() as srv:
            out = tmp_path / "o"
            rc = cli.main(
                [
                    "generate",
                    "--tautulli-url",
                    srv.url,
                    "--tautulli-api-key",
                    "SECRETKEY",
                    "-u",
                    "alice",
                    "--start",
                    "2026-01-01",
                    "--end",
                    "2026-12-31",
                    "--timezone",
                    "UTC",
                    "-o",
                    str(out),
                    "--cache-dir",
                    str(tmp_path / "cache"),
                    "-q",
                    "--cards",
                    "summary,top-artists",
                ]
            )
        assert rc == 0
        assert (out / "alice-2026" / "wrapped.json").exists()
        assert any(r["query"].get("cmd") == "pms_image_proxy" for r in srv.requests)

    def test_no_command_prints_help(self, capsys):
        assert cli.main([]) == 2


def test_example_config_is_valid_toml_and_every_key_is_understood(tmp_path):
    from pathlib import Path

    example = Path(__file__).resolve().parent.parent / "config.example.toml"
    assert config.load_file(example) == {"tautulli": {}, "plex": {}}  # everything commented out

    # Uncomment each `# key = value` example line and make sure the result still parses.
    lines = []
    for line in example.read_text().splitlines():
        stripped = line.lstrip("# ").rstrip()
        if (
            line.startswith("# ")
            and "=" in stripped
            and not stripped.startswith(("Or ", "Which", "Copy", "Precedence"))
        ):
            key = stripped.split("=")[0].strip()
            if key.replace("_", "").isalnum():
                line = stripped
        lines.append(line)
    full = tmp_path / "full.toml"
    full.write_text("\n".join(lines))
    cfg = config.load_file(full)
    assert cfg["tautulli"]["url"] and cfg["plex"]["token"] and cfg["theme"] == "plex"
    args = cli.build_parser().parse_args(["users"])
    assert config.resolve(args, cfg, {}).infer_source() == "tautulli-api"
