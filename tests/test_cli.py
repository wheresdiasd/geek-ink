"""Tests for geek-ink CLI subcommands and exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from geek_ink.cli import main


def test_cli_providers_and_catalog_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    assert "gemini" in out
    assert "fal" in out
    assert "stub" in out

    assert main(["catalog", "list", "--artists"]) == 0
    artist_out = capsys.readouterr().out
    assert "p_nut" in artist_out
    assert "spider_man" not in artist_out


def test_cli_prompt_compile_json(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "prompt",
            "compile",
            "--character",
            "guts",
            "--artist",
            "michela_bottin",
            "--placement",
            "forearm",
            "--mode",
            "flash_sheet",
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
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["prompt", "compile", "--character", "unknown_id", "--artist", "p_nut"]) == 1
    assert "Error:" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exc_info:
        main(["nonexistent-command"])
    assert exc_info.value.code == 2
