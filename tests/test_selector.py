"""Behavioral tests for Pillow pixel+semantic embeddings and MMR selection."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from geek_ink.catalog import load_catalog
from geek_ink.domain import ArtistWork, CharacterCandidateImage, TattooIdea
from geek_ink.matcher import match_character, resolve_artist_selection
from geek_ink.selector import (
    compute_image_embedding,
    cosine_similarity,
    select_artist_works,
    select_diverse_character_refs,
)
from tests.fixture_catalog import load_fixture_catalog


def _save_pattern_image(
    path: Path,
    size: tuple[int, int],
    base_rgb: tuple[int, int, int],
    accent_rgb: tuple[int, int, int],
    pattern: str,
) -> Path:
    img = Image.new("RGB", size, base_rgb)
    draw = ImageDraw.Draw(img)
    w, h = size
    if pattern == "h_stripes":
        for y in range(0, h, 16):
            draw.rectangle((0, y, w, y + 6), fill=accent_rgb)
    elif pattern == "v_stripes":
        for x in range(0, w, 16):
            draw.rectangle((x, 0, x + 6, h), fill=accent_rgb)
    elif pattern == "diagonal":
        for offset in range(-h, w, 24):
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
    img.save(path)
    return path


def test_compute_image_embedding_separates_real_pillow_images(tmp_path: Path) -> None:
    p1 = _save_pattern_image(
        tmp_path / "red1.png", (120, 160), (20, 20, 20), (220, 30, 30), "h_stripes"
    )
    p1_dup = _save_pattern_image(
        tmp_path / "red1_dup.png", (120, 160), (22, 20, 20), (218, 32, 30), "h_stripes"
    )
    p2 = _save_pattern_image(
        tmp_path / "blue2.png", (180, 120), (10, 40, 200), (240, 240, 255), "checker"
    )

    c1 = CharacterCandidateImage(
        image_id="c1",
        character_id="spider_man",
        image_path=str(p1),
        source="test",
        pose_tag="crouched",
        caption="Spider-Man crouched crimson ink",
    )
    c1_dup = CharacterCandidateImage(
        image_id="c1_dup",
        character_id="spider_man",
        image_path=str(p1_dup),
        source="test",
        pose_tag="crouched",
        caption="Spider-Man crouched crimson ink",
    )
    c2 = CharacterCandidateImage(
        image_id="c2",
        character_id="spider_man",
        image_path=str(p2),
        source="test",
        pose_tag="standing",
        angle_tag="profile",
        composition_type="bust_portrait",
        caption="blue skyline bust",
    )

    e1 = compute_image_embedding(c1)
    e1_again = compute_image_embedding(c1)
    e1_dup = compute_image_embedding(c1_dup)
    e2 = compute_image_embedding(c2)

    assert len(e1) == 197
    assert e1 == e1_again
    assert math.isclose(math.sqrt(sum(v * v for v in e1)), 1.0, abs_tol=1e-6)
    assert cosine_similarity(e1, e1_dup) > 0.98
    assert cosine_similarity(e1, e2) < 0.70


def test_compute_image_embedding_missing_file_uses_semantic_fallback(tmp_path: Path) -> None:
    missing = str(tmp_path / "does_not_exist.png")
    c_a = CharacterCandidateImage(
        image_id="a",
        character_id="batman",
        image_path=missing,
        source="test",
        pose_tag="gargoyle_perch",
        angle_tag="low_angle",
        mood_tags=["noir", "gothic"],
    )
    c_b = c_a.model_copy(update={"image_id": "b"})
    c_c = CharacterCandidateImage(
        image_id="c",
        character_id="batman",
        image_path=missing,
        source="test",
        pose_tag="flying_kick",
        angle_tag="top_down",
        composition_type="panel_collage",
        mood_tags=["bright", "pastel"],
    )

    ea = compute_image_embedding(c_a)
    eb = compute_image_embedding(c_b)
    ec = compute_image_embedding(c_c)

    assert math.isclose(math.sqrt(sum(v * v for v in ea)), 1.0, abs_tol=1e-6)
    assert cosine_similarity(ea, eb) == pytest.approx(1.0, abs=1e-6)
    assert cosine_similarity(ea, ec) < 0.50


def test_cosine_similarity_handles_zero_and_mismatched_vectors() -> None:
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)
    with pytest.raises(ValueError, match="Vector lengths differ"):
        cosine_similarity([1.0, 2.0], [1.0])


def test_select_diverse_character_refs_rejects_near_duplicate_and_reports_similarity(
    tmp_path: Path,
) -> None:
    catalog = load_catalog()
    idea = TattooIdea(prompt="Gritty comic ink Spider-Man crouched halftone crimson")
    char_match = match_character(idea, catalog)

    img_paths = {
        "anchor": _save_pattern_image(
            tmp_path / "anchor.png", (120, 160), (15, 15, 15), (230, 20, 20), "h_stripes"
        ),
        "near_dup": _save_pattern_image(
            tmp_path / "near_dup.png", (120, 160), (16, 15, 15), (229, 21, 20), "h_stripes"
        ),
        "blue_checker": _save_pattern_image(
            tmp_path / "blue_checker.png", (180, 120), (10, 30, 220), (245, 245, 245), "checker"
        ),
        "green_v": _save_pattern_image(
            tmp_path / "green_v.png", (100, 180), (15, 180, 40), (250, 240, 20), "v_stripes"
        ),
        "yellow_diag": _save_pattern_image(
            tmp_path / "yellow_diag.png", (160, 160), (245, 220, 30), (30, 30, 120), "diagonal"
        ),
        "mono_circle": _save_pattern_image(
            tmp_path / "mono_circle.png", (140, 140), (250, 250, 250), (0, 0, 0), "circle"
        ),
        "purple_half": _save_pattern_image(
            tmp_path / "purple_half.png", (200, 100), (120, 20, 180), (255, 190, 210), "top_half"
        ),
    }

    candidates = [
        CharacterCandidateImage(
            image_id="anchor",
            character_id="spider_man",
            image_path=str(img_paths["anchor"]),
            source="pinterest",
            pose_tag="crouched",
            composition_type="dynamic_action",
            caption="Spider-Man crouched crimson halftone web strands",
        ),
        CharacterCandidateImage(
            image_id="near_dup",
            character_id="spider_man",
            image_path=str(img_paths["near_dup"]),
            source="pinterest",
            pose_tag="crouched",
            composition_type="dynamic_action",
            caption="Spider-Man crouched crimson halftone web strands",
        ),
        CharacterCandidateImage(
            image_id="blue_checker",
            character_id="spider_man",
            image_path=str(img_paths["blue_checker"]),
            source="pinterest",
            pose_tag="bust",
            composition_type="bust_portrait",
            caption="Spider-Man eye lens close-up",
        ),
        CharacterCandidateImage(
            image_id="green_v",
            character_id="spider_man",
            image_path=str(img_paths["green_v"]),
            source="pinterest",
            pose_tag="swing",
            composition_type="full_limb_flow",
            caption="Spider-Man skyline swing",
        ),
        CharacterCandidateImage(
            image_id="yellow_diag",
            character_id="spider_man",
            image_path=str(img_paths["yellow_diag"]),
            source="pinterest",
            pose_tag="panels",
            composition_type="panel_collage",
            caption="Spider-Man comic panels",
        ),
        CharacterCandidateImage(
            image_id="mono_circle",
            character_id="spider_man",
            image_path=str(img_paths["mono_circle"]),
            source="pinterest",
            pose_tag="badge",
            composition_type="silhouette_badge",
            caption="Spider-Man noir silhouette emblem",
        ),
        CharacterCandidateImage(
            image_id="purple_half",
            character_id="spider_man",
            image_path=str(img_paths["purple_half"]),
            source="pinterest",
            pose_tag="leap",
            composition_type="dynamic_action",
            caption="Spider-Man neon rooftop",
        ),
    ]

    selected, rejected, matrix = select_diverse_character_refs(
        idea,
        char_match,
        candidates,
        k=5,
        lambda_param=0.52,
        max_pairwise_similarity=0.85,
    )

    assert len(selected) == 5
    selected_ids = [item.candidate.image_id for item in selected]
    assert selected_ids[0] == "anchor"
    assert "near_dup" not in selected_ids
    assert "near_dup" in rejected

    assert selected[0].selection_rank == 1
    assert selected[0].max_similarity_to_selected == 0.0
    assert selected[0].diversity_score == 1.0

    assert len(matrix) == len(candidates)
    for row_id, row in matrix.items():
        assert len(row) == len(candidates)
        assert row[row_id] == 1.0
        for col_id, score in row.items():
            assert matrix[col_id][row_id] == score

    prior_ids: list[str] = [selected_ids[0]]
    for rank_idx, item in enumerate(selected[1:], start=2):
        assert item.selection_rank == rank_idx
        expected_max_sim = max(matrix[item.candidate.image_id][sid] for sid in prior_ids)
        assert item.max_similarity_to_selected == expected_max_sim
        assert item.max_similarity_to_selected <= 0.85
        prior_ids.append(item.candidate.image_id)


def test_select_diverse_character_refs_backfills_and_handles_empty(tmp_path: Path) -> None:
    catalog = load_catalog()
    idea = TattooIdea(prompt="Spider-Man forearm")
    char_match = match_character(idea, catalog)

    assert select_diverse_character_refs(idea, char_match, [], k=5) == ([], [], {})

    img = _save_pattern_image(
        tmp_path / "same.png", (80, 80), (10, 10, 10), (200, 50, 50), "circle"
    )
    dups = [
        CharacterCandidateImage(
            image_id=f"d{i}",
            character_id="spider_man",
            image_path=str(img),
            source="test",
            caption="Spider-Man crouch",
        )
        for i in range(3)
    ]
    selected, rejected, matrix = select_diverse_character_refs(
        idea, char_match, dups, k=3, max_pairwise_similarity=0.85
    )
    assert len(selected) == 3
    assert rejected == []
    assert len(matrix) == 3
    assert select_diverse_character_refs(idea, char_match, dups, k=0) == ([], [], {})


def test_select_artist_works_selects_three_distinct_compositions_and_pairs_refs() -> None:
    catalog = load_fixture_catalog()
    idea = TattooIdea(
        prompt="Gritty comic ink Spider-Man halftone chiaroscuro",
        placement="forearm",
        pinned_artist_id="fixture_comic_grit",
    )
    char_match = match_character(idea, catalog)
    artist_selection = resolve_artist_selection(idea, char_match, catalog)

    missing_path = "/tmp/does_not_exist_ref.png"
    candidates = [
        CharacterCandidateImage(
            image_id="ref_bust",
            character_id="spider_man",
            image_path=missing_path,
            source="test",
            composition_type="bust_portrait",
            caption="Spider-Man close-up mask",
        ),
        CharacterCandidateImage(
            image_id="ref_action",
            character_id="spider_man",
            image_path=missing_path,
            source="test",
            composition_type="dynamic_action",
            caption="Spider-Man crouched leap",
        ),
        CharacterCandidateImage(
            image_id="ref_panel",
            character_id="spider_man",
            image_path=missing_path,
            source="test",
            composition_type="panel_collage",
            caption="Spider-Man halftone panels",
        ),
    ]
    selected_refs, _, _ = select_diverse_character_refs(idea, char_match, candidates, k=3)

    works = [
        ArtistWork(
            work_id="bust_1",
            artist_id="fixture_comic_grit",
            title="Spidey Bust Halftone",
            universe_tags=["marvel"],
            character_tags=["spider_man"],
            composition_type="bust_portrait",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["halftone", "chiaroscuro", "comic"],
        ),
        ArtistWork(
            work_id="bust_2",
            artist_id="fixture_comic_grit",
            title="Venom Bust Chiaroscuro",
            universe_tags=["marvel"],
            character_tags=["venom"],
            composition_type="bust_portrait",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["halftone", "chiaroscuro", "comic"],
        ),
        ArtistWork(
            work_id="action_1",
            artist_id="fixture_comic_grit",
            title="Noir Hero Leap",
            universe_tags=["marvel"],
            character_tags=[],
            composition_type="dynamic_action",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["gritty", "ink", "comic"],
        ),
        ArtistWork(
            work_id="panel_1",
            artist_id="fixture_comic_grit",
            title="Comic Panel Spread",
            universe_tags=["marvel"],
            character_tags=[],
            composition_type="panel_collage",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["halftone", "comic"],
        ),
        ArtistWork(
            work_id="same_cat_artist",
            artist_id="fixture_comic_panel",
            title="Panel Spider Splash",
            universe_tags=["marvel"],
            character_tags=["spider_man"],
            composition_type="full_limb_flow",
            palette_mode="full_color",
            placement="forearm",
            tattoo_technique_tags=["halftone", "comic"],
        ),
        ArtistWork(
            work_id="unrelated",
            artist_id="fixture_pixel_retro",
            title="8-bit Sprite",
            universe_tags=["video_games"],
            character_tags=[],
            composition_type="silhouette_badge",
            palette_mode="full_color",
            placement="chest",
            tattoo_technique_tags=["pixel"],
        ),
    ]

    picked = select_artist_works(
        idea,
        char_match,
        artist_selection,
        selected_refs,
        works,
        k=3,
        catalog=catalog,
    )

    assert len(picked) == 3
    comps = [item.work.composition_type for item in picked]
    assert len(set(comps)) == 3
    assert set(comps) == {"bust_portrait", "dynamic_action", "panel_collage"}

    by_id = {item.work.work_id: item for item in picked}
    assert by_id["bust_1"].artist_match_score == 1.0
    assert by_id["bust_1"].universe_character_score == 1.0
    assert by_id["action_1"].universe_character_score == 0.7

    for item in picked:
        expected_total = round(
            0.45 * item.artist_match_score
            + 0.25 * item.universe_character_score
            + 0.30 * item.adaptation_score,
            4,
        )
        assert item.total_score == expected_total
        assert 1 <= len(item.paired_character_image_ids) <= 2

    assert by_id["bust_1"].paired_character_image_ids == ["ref_bust"]
    assert by_id["action_1"].paired_character_image_ids == ["ref_action"]
    assert by_id["panel_1"].paired_character_image_ids == ["ref_panel"]

    all_picked = {
        item.work.work_id: item
        for item in select_artist_works(
            idea,
            char_match,
            artist_selection,
            selected_refs,
            works,
            k=len(works),
            catalog=catalog,
        )
    }
    assert all_picked["same_cat_artist"].artist_match_score == 0.5
    assert all_picked["unrelated"].artist_match_score == 0.15
    assert all_picked["unrelated"].universe_character_score == 0.2
