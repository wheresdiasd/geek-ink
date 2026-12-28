"""Tests for artist works and candidate pool manifest loaders."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from geek_ink.catalog import load_catalog
from geek_ink.works_catalog import WorksCatalogError, load_artist_works, load_candidate_pool
from tests.fixture_catalog import load_fixture_catalog


def _write_png(path: Path, color: tuple[int, int, int] = (20, 40, 80)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), color).save(path)
    return path


def test_load_real_artist_works_catalog() -> None:
    catalog = load_catalog()
    works = load_artist_works(catalog)
    assert works == []


def test_load_artist_works_resolves_relative_paths_and_works_dir_overrides(tmp_path: Path) -> None:
    catalog = load_fixture_catalog()
    works_file = tmp_path / "manifests" / "works.json"
    works_file.parent.mkdir(parents=True)
    manifest_img = _write_png(works_file.parent / "imgs" / "w1.png", (10, 10, 10))
    override_dir = tmp_path / "overrides"
    override_png = _write_png(override_dir / "w2.png", (200, 10, 10))
    override_jpg_path = override_dir / "w3.jpg"
    override_dir.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (10, 200, 10)).save(override_jpg_path, format="JPEG")

    payload = {
        "works": [
            {
                "work_id": "w1",
                "artist_id": "fixture_comic_grit",
                "title": "Relative PNG work",
                "universe_tags": ["marvel"],
                "character_tags": ["spider_man"],
                "composition_type": "dynamic_action",
                "palette_mode": "duotone_accent",
                "placement": "forearm",
                "tattoo_technique_tags": ["halftone"],
                "image_path": "imgs/w1.png",
            },
            {
                "work_id": "w2",
                "artist_id": "fixture_comic_grit",
                "title": "Override PNG work",
                "universe_tags": ["dc"],
                "character_tags": ["batman"],
                "composition_type": "bust_portrait",
                "palette_mode": "duotone_accent",
                "placement": "forearm",
                "tattoo_technique_tags": ["crosshatching"],
                "image_path": None,
            },
            {
                "work_id": "w3",
                "artist_id": "fixture_comic_grit",
                "title": "Override JPG work",
                "universe_tags": ["marvel"],
                "character_tags": ["venom"],
                "composition_type": "panel_collage",
                "palette_mode": "black_and_grey",
                "placement": "forearm",
                "tattoo_technique_tags": ["spot_black"],
                "image_path": None,
            },
        ]
    }
    works_file.write_text(json.dumps(payload), encoding="utf-8")

    works = load_artist_works(catalog, works_path=works_file, works_dir=override_dir)
    by_id = {w.work_id: w for w in works}
    assert by_id["w1"].image_path == str(manifest_img.resolve())
    assert by_id["w2"].image_path == str(override_png.resolve())
    assert by_id["w3"].image_path == str(override_jpg_path.resolve())


@pytest.mark.parametrize(
    ("bad_work", "expected_msg"),
    [
        (
            {
                "work_id": "dup",
                "artist_id": "fixture_comic_grit",
                "title": "Dup",
                "universe_tags": ["marvel"],
                "character_tags": ["spider_man"],
                "composition_type": "dynamic_action",
                "palette_mode": "duotone_accent",
                "placement": "forearm",
                "tattoo_technique_tags": ["halftone"],
            },
            "Duplicate work_id",
        ),
        (
            {
                "work_id": "bad_artist",
                "artist_id": "nonexistent_artist",
                "title": "Bad artist",
                "universe_tags": ["marvel"],
                "character_tags": ["spider_man"],
                "composition_type": "dynamic_action",
                "palette_mode": "duotone_accent",
                "placement": "forearm",
                "tattoo_technique_tags": ["halftone"],
            },
            "unknown artist_id",
        ),
        (
            {
                "work_id": "bad_univ",
                "artist_id": "fixture_comic_grit",
                "title": "Bad universe",
                "universe_tags": ["fake_universe"],
                "character_tags": ["spider_man"],
                "composition_type": "dynamic_action",
                "palette_mode": "duotone_accent",
                "placement": "forearm",
                "tattoo_technique_tags": ["halftone"],
            },
            "unknown universe_tags",
        ),
        (
            {
                "work_id": "bad_char",
                "artist_id": "fixture_comic_grit",
                "title": "Bad character",
                "universe_tags": ["marvel"],
                "character_tags": ["fake_character"],
                "composition_type": "dynamic_action",
                "palette_mode": "duotone_accent",
                "placement": "forearm",
                "tattoo_technique_tags": ["halftone"],
            },
            "unknown character_tags",
        ),
    ],
)
def test_load_artist_works_rejects_invalid_catalog_refs(
    tmp_path: Path,
    bad_work: dict[str, object],
    expected_msg: str,
) -> None:
    catalog = load_fixture_catalog()
    works_list: list[dict[str, object]] = [bad_work]
    if bad_work["work_id"] == "dup":
        works_list.append(dict(bad_work))
    works_file = tmp_path / "works.json"
    works_file.write_text(json.dumps(works_list), encoding="utf-8")

    with pytest.raises(WorksCatalogError, match=expected_msg):
        load_artist_works(catalog, works_path=works_file)


def test_load_candidate_pool_from_file_dir_and_errors(tmp_path: Path) -> None:
    pool_dir = tmp_path / "pool"
    img_a = _write_png(pool_dir / "refs" / "a.png")
    manifest = pool_dir / "candidates.json"
    payload = {
        "candidates": [
            {
                "image_id": "c1",
                "character_id": "spider_man",
                "image_path": "refs/a.png",
                "source": "local",
                "caption": "Spider-Man leaping",
            }
        ]
    }
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    from_dir = load_candidate_pool(pool_dir)
    from_file = load_candidate_pool(manifest)
    assert from_dir == from_file
    assert from_dir[0].image_path == str(img_a.resolve())

    list_manifest = tmp_path / "list_candidates.json"
    list_manifest.write_text(json.dumps(payload["candidates"]), encoding="utf-8")
    from_list = load_candidate_pool(list_manifest)
    assert from_list[0].image_id == "c1"
    assert from_list[0].image_path == str((tmp_path / "refs" / "a.png").resolve())

    with pytest.raises(WorksCatalogError, match="Manifest file not found"):
        load_candidate_pool(tmp_path / "missing")

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(WorksCatalogError, match="Invalid JSON"):
        load_candidate_pool(bad_json)

    dup_manifest = tmp_path / "dup.json"
    dup_manifest.write_text(
        json.dumps([payload["candidates"][0], payload["candidates"][0]]),
        encoding="utf-8",
    )
    with pytest.raises(WorksCatalogError, match="Duplicate candidate image_id"):
        load_candidate_pool(dup_manifest)
