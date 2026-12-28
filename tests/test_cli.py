"""Tests for geek-ink CLI subcommands and exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from geek_ink.cli import main
from tests.fixture_catalog import write_fixture_catalog_dir


def test_cli_providers_and_catalog_list(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    assert "gemini" in out
    assert "fal" in out
    assert "stub" in out

    assert main(["catalog", "list", "--artists"]) == 0
    empty_artist_out = capsys.readouterr().out
    assert "Artist style profiles (0):" in empty_artist_out

    cat_dir = write_fixture_catalog_dir(tmp_path / "fixture_cat")
    assert main(["catalog", "list", "--artists", "--catalog-dir", str(cat_dir)]) == 0
    artist_out = capsys.readouterr().out
    assert "fixture_comic_grit" in artist_out
    assert "spider_man" not in artist_out


def test_cli_prompt_compile_json(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cat_dir = write_fixture_catalog_dir(tmp_path / "fixture_cat")
    code = main(
        [
            "prompt",
            "compile",
            "--character",
            "guts",
            "--artist",
            "fixture_fine_manga",
            "--placement",
            "forearm",
            "--mode",
            "flash_sheet",
            "--catalog-dir",
            str(cat_dir),
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert "SUBJECT_REFERENCE" in payload["universal_prompt"]
    assert payload["whisk_subject"]


def test_cli_daily_and_gallery_build(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runs_dir = tmp_path / "runs"
    cat_dir = write_fixture_catalog_dir(tmp_path / "fixture_cat")
    code = main(
        [
            "daily",
            "--date",
            "2026-12-28",
            "--count",
            "2",
            "--provider",
            "stub",
            "--runs-dir",
            str(runs_dir),
            "--catalog-dir",
            str(cat_dir),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "2026-12-28" in out
    assert (runs_dir / "2026-12-28" / "gallery.html").is_file()
    assert (runs_dir / "index.html").is_file()

    assert main(["gallery", "build", "--runs-dir", str(runs_dir)]) == 0
    assert "Built 1 daily galleries" in capsys.readouterr().out


def test_cli_returns_nonzero_on_domain_and_usage_errors(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cat_dir = write_fixture_catalog_dir(tmp_path / "fixture_cat")
    assert (
        main(
            [
                "prompt",
                "compile",
                "--character",
                "unknown_id",
                "--artist",
                "fixture_comic_grit",
                "--catalog-dir",
                str(cat_dir),
            ]
        )
        == 1
    )
    assert "Error:" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exc_info:
        main(["nonexistent-command"])
    assert exc_info.value.code == 2
