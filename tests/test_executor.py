"""End-to-end tests for compile_execution_prompt, executor, HTML report, and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw

from geek_ink.cli import main
from geek_ink.cli_generators import CLIGeneratorError
from geek_ink.domain import (
    ArtistWork,
    CharacterCandidateImage,
    CompositionType,
    ExecutionPlan,
    TattooIdea,
)
from geek_ink.executor import execute_tattoo_idea
from tests.fixture_catalog import (
    build_fixture_works,
    load_fixture_catalog,
    write_fixture_catalog_dir,
)


def _save_pattern_image(
    path: Path,
    size: tuple[int, int],
    base_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    pattern: str,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, base_rgb)
    draw = ImageDraw.Draw(img)
    w, h = size
    if pattern == "h_stripes":
        for y in range(0, h, 14):
            draw.rectangle((0, y, w, y + 6), fill=accent_rgb)
    elif pattern == "v_stripes":
        for x in range(0, w, 14):
            draw.rectangle((x, 0, x + 6, h), fill=accent_rgb)
    elif pattern == "diagonal":
        for offset in range(-h, w, 20):
            draw.line([(offset, 0), (offset + h, h)], fill=accent_rgb, width=8)
    elif pattern == "checker":
        cell = 16
        for y in range(0, h, cell):
            for x in range(0, w, cell):
                if ((x // cell) + (y // cell)) % 2 == 0:
                    draw.rectangle((x, y, x + cell, y + cell), fill=accent_rgb)
    elif pattern == "circle":
        draw.ellipse((w // 4, h // 4, (3 * w) // 4, (3 * h) // 4), fill=accent_rgb)
    elif pattern == "top_half":
        draw.rectangle((0, 0, w, h // 2), fill=accent_rgb)
    img.save(path, format="PNG")
    return path


def _build_candidates(tmp_path: Path) -> list[CharacterCandidateImage]:
    cdir = tmp_path / "candidates"
    specs: list[
        tuple[
            str,
            tuple[int, int],
            tuple[int, int, int],
            tuple[int, int, int],
            str,
            str,
            CompositionType,
        ]
    ] = [
        (
            "anchor",
            (120, 160),
            (15, 15, 15),
            (230, 20, 20),
            "h_stripes",
            "crouched",
            "dynamic_action",
        ),
        (
            "near_dup",
            (120, 160),
            (16, 15, 15),
            (229, 21, 20),
            "h_stripes",
            "crouched",
            "dynamic_action",
        ),
        (
            "bust_blue",
            (180, 120),
            (10, 30, 220),
            (245, 245, 245),
            "checker",
            "portrait",
            "bust_portrait",
        ),
        (
            "swing_green",
            (100, 180),
            (15, 180, 40),
            (250, 240, 20),
            "v_stripes",
            "swinging",
            "full_limb_flow",
        ),
        (
            "panel_gold",
            (160, 160),
            (245, 220, 30),
            (30, 30, 120),
            "diagonal",
            "split",
            "panel_collage",
        ),
        (
            "badge_mono",
            (140, 140),
            (250, 250, 250),
            (0, 0, 0),
            "circle",
            "emblem",
            "silhouette_badge",
        ),
        (
            "leap_purple",
            (200, 100),
            (120, 20, 180),
            (255, 190, 210),
            "top_half",
            "leaping",
            "dynamic_action",
        ),
    ]
    candidates: list[CharacterCandidateImage] = []
    for image_id, size, base_rgb, accent_rgb, pattern, pose, comp in specs:
        path = _save_pattern_image(cdir / f"{image_id}.png", size, base_rgb, accent_rgb, pattern)
        caption = (
            "Spider-Man crouched crimson halftone web"
            if image_id in {"anchor", "near_dup"}
            else f"Spider-Man {pose} <script>alert(1)</script>"
        )
        candidates.append(
            CharacterCandidateImage(
                image_id=image_id,
                character_id="spider_man",
                image_path=str(path),
                source="pinterest",
                pose_tag=pose,
                angle_tag="low_angle",
                expression_tag="intense",
                composition_type=comp,
                caption=caption,
            )
        )
    return candidates


def _build_works_with_images(tmp_path: Path) -> list[ArtistWork]:
    works_dir = tmp_path / "works_imgs"
    works = build_fixture_works()
    updated: list[ArtistWork] = []
    for work in works:
        if work.artist_id == "fixture_comic_grit":
            path = _save_pattern_image(
                works_dir / f"{work.work_id}.png",
                (96, 96),
                (25, 25, 25),
                (200, 50, 50),
                "diagonal",
            )
            work = work.model_copy(update={"image_path": str(path)})
        updated.append(work)
    return updated


def test_execute_tattoo_idea_end_to_end_pinned_5_plus_3_and_escaping(tmp_path: Path) -> None:
    catalog = load_fixture_catalog()
    candidates = _build_candidates(tmp_path)
    works = _build_works_with_images(tmp_path)
    out_dir = tmp_path / "run_out"

    idea = TattooIdea(
        prompt='Gritty comic ink Spider-Man halftone crimson <img src=x onerror="alert(2)">',
        placement="forearm",
        output_mode="flash_sheet",
        pinned_artist_id="fixture_comic_grit",
    )

    result = execute_tattoo_idea(
        idea=idea,
        catalog=catalog,
        works=works,
        candidates=candidates,
        output_dir=out_dir,
        generator="stub",
        execution_id="exec-test-01",
    )

    assert result.plan.execution_id == "exec-test-01"
    assert result.plan.character_match.character.id == "spider_man"
    assert result.plan.artist_selection.pinned is True
    assert result.plan.artist_selection.selected.artist.id == "fixture_comic_grit"
    assert len(result.plan.artist_selection.suggestions) == 3

    selected_char_ids = [item.candidate.image_id for item in result.plan.selected_character_images]
    assert len(selected_char_ids) == 5
    assert "near_dup" not in selected_char_ids
    assert "near_dup" in result.plan.rejected_near_duplicates
    assert len(result.plan.selected_artist_works) == 3

    prompt_text = Path(result.prompt_file).read_text(encoding="utf-8")
    assert "[IMAGE 1: SUBJECT_REFERENCE]" in prompt_text
    assert "[IMAGE 5: SUBJECT_REFERENCE]" in prompt_text
    assert "[IMAGE 6: STYLE_REFERENCE]" in prompt_text
    assert "[IMAGE 8: STYLE_REFERENCE]" in prompt_text
    assert "arm photo" in prompt_text.lower()
    assert "fresh dynamic pose" in prompt_text.lower()
    assert "halftone grit" in prompt_text.lower()
    assert result.plan.compiled_prompt.lint_issues == []

    assert Path(result.output_image).is_file()
    with Image.open(result.output_image) as img:
        img.verify()

    reloaded_plan = ExecutionPlan.model_validate_json(
        Path(result.plan_json).read_text(encoding="utf-8")
    )
    assert reloaded_plan.execution_id == "exec-test-01"
    assert (out_dir / "whisk_pack.json").is_file()

    assert result.comparison_image is not None
    comparison_path = Path(result.comparison_image)
    assert comparison_path.is_file()
    with Image.open(comparison_path) as comp_img:
        assert comp_img.format == "PNG"
        assert comp_img.size == (1800, 1120)

    report_html = Path(result.report_html).read_text(encoding="utf-8")
    assert "Input vs Output" in report_html
    assert "data:image/" in report_html
    assert 'src="../' not in report_html
    assert "PINNED" in report_html
    assert "Rejected Near-Duplicates" in report_html
    assert "Pairwise Cosine Similarity Heatmap" in report_html
    assert "near_dup" in report_html
    assert "<script>alert(1)</script>" not in report_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in report_html
    assert '<img src=x onerror="alert(2)">' not in report_html
    assert "&lt;img src=x onerror=&quot;alert(2)&quot;&gt;" in report_html
    assert "http://" not in report_html or "instagram.com" in report_html


def test_execute_persists_plan_before_cli_generator_failure_and_supports_claude_agy(
    tmp_path: Path,
) -> None:
    catalog = load_fixture_catalog()
    candidates = _build_candidates(tmp_path)
    works = _build_works_with_images(tmp_path)
    idea = TattooIdea(
        prompt="Gritty comic ink Spider-Man halftone crimson",
        placement="forearm",
        output_mode="on_skin",
        pinned_artist_id="fixture_comic_grit",
    )

    fail_dir = tmp_path / "fail_503"
    with (
        patch(
            "geek_ink.executor.refine_prompt_with_claude_cli",
            return_value="Claude refined brief for Spider-Man forearm",
        ),
        patch(
            "geek_ink.executor.generate_image_with_agy_cli",
            side_effect=CLIGeneratorError("HTTP 503 <no capacity>"),
        ),
        pytest.raises(CLIGeneratorError, match="HTTP 503"),
    ):
        execute_tattoo_idea(
            idea=idea,
            catalog=catalog,
            works=works,
            candidates=candidates,
            output_dir=fail_dir,
            generator="claude+agy",
        )

    assert (fail_dir / "plan.json").is_file()
    assert (fail_dir / "prompt.txt").is_file()
    assert (fail_dir / "whisk_pack.json").is_file()
    assert (fail_dir / "refined_brief.txt").is_file()
    assert (fail_dir / "report.html").is_file()
    fail_html = (fail_dir / "report.html").read_text(encoding="utf-8")
    assert "Generation Error" in fail_html
    assert "HTTP 503 &lt;no capacity&gt;" in fail_html
    assert "Claude refined brief for Spider-Man forearm" in fail_html
    assert (
        (fail_dir / "refined_brief.txt").read_text(encoding="utf-8")
        == "Claude refined brief for Spider-Man forearm"
    )

    ok_dir = tmp_path / "ok_claude_agy"

    def fake_agy(
        prompt: str,
        subject_paths: list[Path],
        style_paths: list[Path],
        output_path: Path,
    ) -> Path:
        assert prompt == "Claude refined brief"
        assert len(subject_paths) == 5
        assert len(style_paths) >= 1
        Image.new("RGB", (48, 48), (180, 30, 30)).save(output_path, format="PNG")
        return output_path

    with (
        patch(
            "geek_ink.executor.refine_prompt_with_claude_cli",
            return_value="Claude refined brief",
        ),
        patch("geek_ink.executor.generate_image_with_agy_cli", side_effect=fake_agy),
    ):
        result = execute_tattoo_idea(
            idea=idea,
            catalog=catalog,
            works=works,
            candidates=candidates,
            output_dir=ok_dir,
            generator="claude+agy",
        )

    assert result.generator == "claude+agy"
    assert result.model == "claude+agy"
    assert result.refined_brief_file == str(ok_dir / "refined_brief.txt")
    html_text = Path(result.report_html).read_text(encoding="utf-8")
    assert "Claude-Refined Art Direction Brief" in html_text
    assert "Claude refined brief" in html_text


def test_cli_execute_success_and_error_exit_codes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    candidates = _build_candidates(tmp_path)
    manifest_dir = tmp_path / "manifest_dir"
    manifest_dir.mkdir()
    manifest_path = manifest_dir / "candidates.json"
    manifest_path.write_text(
        json.dumps({"candidates": [c.model_dump() for c in candidates]}),
        encoding="utf-8",
    )
    out_dir = tmp_path / "cli_out"
    cat_dir = write_fixture_catalog_dir(tmp_path / "fixture_cat")
    works_manifest = tmp_path / "fixture_works.json"
    works_manifest.write_text(
        json.dumps({"works": [w.model_dump() for w in build_fixture_works()]}),
        encoding="utf-8",
    )

    code = main(
        [
            "execute",
            "--idea",
            "Gritty comic ink Spider-Man halftone crimson",
            "--artist",
            "fixture_comic_grit",
            "--placement",
            "forearm",
            "--mode",
            "flash_sheet",
            "--catalog-dir",
            str(cat_dir),
            "--works-manifest",
            str(works_manifest),
            "--candidates-manifest",
            str(manifest_dir),
            "--generator",
            "stub",
            "--output-dir",
            str(out_dir),
        ]
    )
    assert code == 0
    stdout = capsys.readouterr().out
    assert "Stage 1 (Character): Spider-Man" in stdout
    assert "Stage 2 (Artist):" in stdout
    assert "PINNED" in stdout
    assert "Stage 3 (Char Refs): selected 5/7" in stdout
    assert "Stage 4 (Works):     selected 3" in stdout
    assert "Stage 5 (Generate):  stub" in stdout
    assert (out_dir / "report.html").is_file()
    assert (out_dir / "plan.json").is_file()

    missing_code = main(
        [
            "execute",
            "--idea",
            "Spider-Man",
            "--candidates-manifest",
            str(tmp_path / "does_not_exist.json"),
            "--output-dir",
            str(tmp_path / "missing_out"),
        ]
    )
    assert missing_code == 1
    assert "Error:" in capsys.readouterr().err

    with patch(
        "geek_ink.executor.generate_image_with_agy_cli",
        side_effect=CLIGeneratorError("HTTP 503 capacity exhausted"),
    ):
        cli_err_code = main(
            [
                "execute",
                "--idea",
                "Spider-Man",
                "--catalog-dir",
                str(cat_dir),
                "--candidates-manifest",
                str(manifest_path),
                "--generator",
                "agy",
                "--output-dir",
                str(tmp_path / "agy_fail_out"),
            ]
        )
    assert cli_err_code == 1
    assert "HTTP 503 capacity exhausted" in capsys.readouterr().err
