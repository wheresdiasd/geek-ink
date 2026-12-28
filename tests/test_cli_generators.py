"""Tests for mocked `claude` and `agy` CLI generator subprocess bridges."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from geek_ink.cli_generators import (
    CLIGeneratorError,
    build_reference_sheets,
    generate_image_with_agy_cli,
    generate_image_with_claude_cli,
    refine_prompt_with_claude_cli,
)


def _sample_refs(tmp_path: Path) -> tuple[list[Path], list[Path]]:
    subj_dir = tmp_path / "subjects"
    style_dir = tmp_path / "styles"
    subj_dir.mkdir()
    style_dir.mkdir()
    s1 = subj_dir / "s1.png"
    s2 = subj_dir / "s2.png"
    w1 = style_dir / "w1.png"
    for path in (s1, s2, w1):
        Image.new("RGB", (16, 16), (30, 60, 90)).save(path)
    return [s1, s2], [w1]


def test_refine_prompt_with_claude_cli_builds_exact_argv(tmp_path: Path) -> None:
    subject_paths, style_paths = _sample_refs(tmp_path)
    captured: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.append(argv)
        assert kwargs["capture_output"] is True
        assert kwargs["text"] is True
        assert kwargs["timeout"] == 90
        return subprocess.CompletedProcess(
            argv,
            returncode=0,
            stdout="Refined dynamic Spider-Man halftone forearm prompt.\n",
            stderr="",
        )

    with patch("geek_ink.cli_generators.subprocess.run", side_effect=fake_run):
        result = refine_prompt_with_claude_cli(
            prompt="Base compiled prompt",
            subject_paths=subject_paths,
            style_paths=style_paths,
            claude_bin="/custom/claude",
            timeout_seconds=90,
        )

    assert result == "Refined dynamic Spider-Man halftone forearm prompt."
    argv = captured[0]
    assert argv[0] == "/custom/claude"
    assert argv[1] == "-p"
    assert "Base compiled prompt" in argv[2]
    assert "[IMAGE 1: SUBJECT_REFERENCE]" in argv[2]
    assert "[IMAGE 3: STYLE_REFERENCE]" in argv[2]
    assert argv[3:5] == ["--allowedTools", "Read"]
    assert argv[5:] == [
        "--add-dir",
        str((tmp_path / "subjects").resolve()),
        "--add-dir",
        str((tmp_path / "styles").resolve()),
    ]


def test_refine_prompt_with_claude_cli_errors(tmp_path: Path) -> None:
    subject_paths, style_paths = _sample_refs(tmp_path)

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            side_effect=FileNotFoundError("No such file"),
        ),
        pytest.raises(CLIGeneratorError, match="Failed to invoke Claude CLI"),
    ):
        refine_prompt_with_claude_cli("prompt", subject_paths, style_paths)

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="claude", timeout=10),
        ),
        pytest.raises(CLIGeneratorError, match="timed out after 10s"),
    ):
        refine_prompt_with_claude_cli(
            "prompt", subject_paths, style_paths, timeout_seconds=10
        )

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["claude"], returncode=1, stdout="", stderr="auth expired"
            ),
        ),
        pytest.raises(CLIGeneratorError, match="auth expired"),
    ):
        refine_prompt_with_claude_cli("prompt", subject_paths, style_paths)

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["claude"], returncode=0, stdout="   \n", stderr=""
            ),
        ),
        pytest.raises(CLIGeneratorError, match="empty stdout"),
    ):
        refine_prompt_with_claude_cli("prompt", subject_paths, style_paths)


def test_generate_image_with_agy_cli_builds_argv_and_validates_png(tmp_path: Path) -> None:
    subject_paths, style_paths = _sample_refs(tmp_path)
    out_path = tmp_path / "out" / "output.png"
    captured: list[list[str]] = []

    def fake_run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.append(argv)
        assert kwargs["timeout"] == 120
        Image.new("RGB", (64, 64), (200, 40, 40)).save(out_path, format="PNG")
        return subprocess.CompletedProcess(
            argv,
            returncode=0,
            stdout=str(out_path.resolve()),
            stderr="",
        )

    with patch("geek_ink.cli_generators.subprocess.run", side_effect=fake_run):
        saved = generate_image_with_agy_cli(
            prompt="Sharp refined prompt",
            subject_paths=subject_paths,
            style_paths=style_paths,
            output_path=out_path,
            agy_bin="/custom/agy",
            timeout_seconds=120,
        )

    assert saved == out_path.resolve()
    assert saved.is_file()
    argv = captured[0]
    assert argv[0] == "/custom/agy"
    assert argv[1] == "-p"
    assert "Sharp refined prompt" in argv[2]
    assert str(out_path.resolve()) in argv[2]
    assert argv[3:6] == ["--dangerously-skip-permissions", "--print-timeout", "120s"]
    assert "subject_sheet.png" in argv[2]
    assert "SUBJECT_REFERENCE_SHEET" in argv[2]
    assert "STYLE_REFERENCE_SHEET" in argv[2]
    assert (out_path.parent / "subject_sheet.png").is_file()
    assert argv[6:] == [
        "--add-dir",
        str(out_path.parent.resolve()),
        "--add-dir",
        str((tmp_path / "styles").resolve()),
    ]


def test_build_reference_sheets_and_claude_generator(tmp_path: Path) -> None:
    subject_paths, style_paths = _sample_refs(tmp_path)
    sheet_dir = tmp_path / "sheets"
    subj_sheet, style_sheet = build_reference_sheets(subject_paths, style_paths, sheet_dir)
    assert subj_sheet is not None and subj_sheet.name == "subject_sheet.png"
    assert subj_sheet.is_file()
    assert style_sheet == style_paths[0].resolve()

    out_path = tmp_path / "claude_out" / "output.png"
    captured: list[list[str]] = []

    def fake_claude(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.append(argv)
        Image.new("RGB", (64, 64), (10, 10, 10)).save(out_path, format="PNG")
        return subprocess.CompletedProcess(argv, returncode=0, stdout=str(out_path), stderr="")

    with patch("geek_ink.cli_generators.subprocess.run", side_effect=fake_claude):
        saved = generate_image_with_claude_cli(
            "Gritty flash prompt",
            subject_paths,
            style_paths,
            out_path,
            claude_bin="/custom/claude",
        )
    assert saved == out_path.resolve()
    argv = captured[0]
    assert argv[0] == "/custom/claude"
    assert argv[1] == "-p"
    assert "subject_sheet.png" in argv[2]
    assert "--dangerously-skip-permissions" in argv
    assert "placeholder" in argv[2].lower()

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["claude"],
                returncode=0,
                stdout="No raster image generation tool available in Canva MCP",
                stderr="",
            ),
        ),
        pytest.raises(CLIGeneratorError, match="No raster image generation tool"),
    ):
        generate_image_with_claude_cli("prompt", subject_paths, style_paths, out_path)


def test_generate_image_with_agy_cli_surfaces_503_and_invalid_png(tmp_path: Path) -> None:
    subject_paths, style_paths = _sample_refs(tmp_path)
    out_path = tmp_path / "output.png"

    # Pre-seed a stale file to confirm failed calls never masquerade as success.
    Image.new("RGB", (16, 16), (0, 0, 0)).save(out_path, format="PNG")

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["agy"],
                returncode=0,
                stdout="HTTP 503 No capacity available for image model",
                stderr="",
            ),
        ),
        pytest.raises(CLIGeneratorError, match="HTTP 503 No capacity available"),
    ):
        generate_image_with_agy_cli("prompt", subject_paths, style_paths, out_path)

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["agy"],
                returncode=1,
                stdout="",
                stderr="503 MODEL_CAPACITY_EXHAUSTED",
            ),
        ),
        pytest.raises(CLIGeneratorError, match="503 MODEL_CAPACITY_EXHAUSTED"),
    ):
        generate_image_with_agy_cli("prompt", subject_paths, style_paths, out_path)

    def write_corrupt(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        out_path.write_bytes(b"not a valid png")
        return subprocess.CompletedProcess(argv, returncode=0, stdout="wrote file", stderr="")

    with (
        patch("geek_ink.cli_generators.subprocess.run", side_effect=write_corrupt),
        pytest.raises(CLIGeneratorError, match="invalid image"),
    ):
        generate_image_with_agy_cli("prompt", subject_paths, style_paths, out_path)

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            side_effect=FileNotFoundError("agy missing"),
        ),
        pytest.raises(CLIGeneratorError, match="Failed to invoke agy CLI"),
    ):
        generate_image_with_agy_cli("prompt", subject_paths, style_paths, out_path)

    with (
        patch(
            "geek_ink.cli_generators.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="agy", timeout=5),
        ),
        pytest.raises(CLIGeneratorError, match="timed out after 5s"),
    ):
        generate_image_with_agy_cli(
            "prompt", subject_paths, style_paths, out_path, timeout_seconds=5
        )
