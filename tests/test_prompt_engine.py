"""Tests for multi-reference prompt compilation and contradiction linting."""

from __future__ import annotations

from geek_ink.domain import OutputMode, ReferenceImage, TattooBrief
from geek_ink.prompt_engine import compile_prompt, lint_prompt
from tests.fixture_catalog import load_fixture_catalog


def _make_brief(output_mode: OutputMode = "flash_sheet") -> TattooBrief:
    catalog = load_fixture_catalog()
    universe = catalog.get_universe("anime_manga")
    character = catalog.get_character("guts")
    artist = catalog.get_artist("fixture_fine_manga")
    return TattooBrief(
        brief_id="2026-12-28-guts-fixture_fine_manga",
        date="2026-12-28",
        character=character,
        universe=universe,
        artist=artist,
        placement="forearm",
        output_mode=output_mode,
        subject_refs=[
            ReferenceImage(
                role="subject",
                source="rss",
                label="Berserk panel ref",
                local_path="/tmp/guts.png",
            )
        ],
        style_refs=[
            ReferenceImage(
                role="style",
                source="local",
                label="Fine-line tattoo style ref",
                local_path="/tmp/style.png",
            )
        ],
    )


def test_compile_prompt_assigns_numbered_roles_and_passes_lint() -> None:
    brief = _make_brief("flash_sheet")
    compiled = compile_prompt(brief)

    assert "[IMAGE 1: SUBJECT_REFERENCE]" in compiled.universal_prompt
    assert "[IMAGE 2: STYLE_REFERENCE]" in compiled.universal_prompt
    assert "Never copy the subject matter, pose, watermark, signature" in compiled.universal_prompt
    assert brief.artist.style_dna.linework in compiled.universal_prompt
    assert brief.artist.style_dna.negative_space in compiled.universal_prompt
    assert "forearm" in compiled.universal_prompt
    assert "flash sheet" in compiled.universal_prompt.lower()
    assert "skin pores" in compiled.negative_constraints
    assert compiled.whisk_subject.strip()
    assert compiled.whisk_scene.strip()
    assert compiled.whisk_style.strip()
    assert compiled.lint_issues == []


def test_compile_prompt_numbers_multiple_refs_sequentially() -> None:
    brief = _make_brief("on_skin").model_copy(
        update={
            "subject_refs": [
                ReferenceImage(role="subject", source="rss", label="Ref A"),
                ReferenceImage(role="subject", source="rss", label="Ref B"),
            ],
            "style_refs": [
                ReferenceImage(role="style", source="local", label="Style A"),
            ],
        }
    )
    compiled = compile_prompt(brief)
    assert "[IMAGE 1: SUBJECT_REFERENCE]" in compiled.universal_prompt
    assert "[IMAGE 2: SUBJECT_REFERENCE]" in compiled.universal_prompt
    assert "[IMAGE 3: STYLE_REFERENCE]" in compiled.universal_prompt
    assert "flat white paper background" in compiled.negative_constraints
    assert compiled.lint_issues == []


def test_lint_prompt_flags_contradictions_and_missing_guardrails() -> None:
    brief = _make_brief("on_skin")
    compiled = compile_prompt(brief)
    broken = compiled.model_copy(
        update={
            "universal_prompt": "A design on a flat white paper flash sheet without roles.",
            "gemini_instruction": "Make a cool tattoo.",
            "flux_instruction": "Make a tattoo.",
            "whisk_style": "",
        }
    )
    issues = lint_prompt(broken, brief)
    codes = {issue.code for issue in issues}
    assert "missing_subject_role" in codes
    assert "missing_style_role" in codes
    assert "missing_anti_copy_guardrail" in codes
    assert "empty_whisk_style" in codes
    assert "mode_contradiction" in codes


def test_lint_prompt_flags_flash_sheet_with_skin_terms() -> None:
    brief = _make_brief("flash_sheet")
    compiled = compile_prompt(brief)
    contradictory = compiled.model_copy(
        update={
            "universal_prompt": compiled.universal_prompt
            + "\nClose-up showing forearm hair and skin pores."
        }
    )
    issues = lint_prompt(contradictory, brief)
    assert any(issue.code == "mode_contradiction" for issue in issues)
