"""Tests for domain validation and catalog loading."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from geek_ink.catalog import CatalogError, load_catalog
from geek_ink.domain import CharacterSpec, StyleDNA


def test_load_real_catalog_has_expected_counts_and_unique_ids() -> None:
    catalog = load_catalog()
    assert len(catalog.universes) == 8
    assert len(catalog.all_characters()) == 28
    assert len(catalog.artists) == 50

    universe_ids = [u.id for u in catalog.universes]
    assert len(universe_ids) == len(set(universe_ids))

    character_ids = [c.id for c in catalog.all_characters()]
    assert len(character_ids) == len(set(character_ids))

    artist_ids = [a.id for a in catalog.artists]
    assert len(artist_ids) == len(set(artist_ids))

    artist_handles = [a.handle.lower() for a in catalog.artists]
    assert len(artist_handles) == len(set(artist_handles))


def test_real_catalog_entries_have_populated_fields() -> None:
    catalog = load_catalog()
    for universe in catalog.universes:
        assert universe.characters
        for character in universe.characters:
            assert character.universe_id == universe.id
            assert character.visual_motifs
            assert character.iconic_props
            assert character.color_cues
            assert character.pinterest_queries

    for artist in catalog.artists:
        assert artist.handle.startswith("@")
        expected_url = f"https://www.instagram.com/{artist.handle.removeprefix('@')}/"
        assert artist.instagram_url == expected_url
        assert artist.category
        assert artist.pinterest_queries
        assert artist.specialties
        assert artist.inspiration_notes
        dna = artist.style_dna
        assert dna.substyle
        assert dna.linework
        assert dna.shading
        assert dna.color_palette
        assert dna.composition
        assert dna.negative_space
        assert dna.contrast_notes
        assert dna.skin_flow_notes


def test_catalog_lookups_return_items_and_raise_on_unknown_id() -> None:
    catalog = load_catalog()
    assert catalog.get_universe("marvel").name == "Marvel"
    assert catalog.get_character("guts").universe_id == "anime_manga"
    assert catalog.get_artist("p_nut").handle == "@ink.by.pnut"

    with pytest.raises(CatalogError):
        catalog.get_universe("missing_universe")
    with pytest.raises(CatalogError):
        catalog.get_character("missing_character")
    with pytest.raises(CatalogError):
        catalog.get_artist("missing_artist")


def test_domain_models_forbid_extra_fields_and_empty_required_lists() -> None:
    with pytest.raises(ValidationError):
        CharacterSpec.model_validate(
            {
                "id": "x",
                "name": "X",
                "universe_id": "marvel",
                "visual_motifs": ["a"],
                "iconic_props": ["b"],
                "color_cues": ["c"],
                "pinterest_queries": ["d"],
                "unexpected": "nope",
            }
        )

    with pytest.raises(ValidationError):
        StyleDNA.model_validate(
            {
                "substyle": "",
                "linework": "bold",
                "shading": "cel",
                "color_palette": "neon",
                "composition": "center",
                "negative_space": "open",
                "contrast_notes": "high",
                "skin_flow_notes": "vertical",
            }
        )


def test_load_catalog_rejects_mismatched_universe_id(tmp_path: Path) -> None:
    (tmp_path / "universes.json").write_text(
        json.dumps(
            {
                "universes": [
                    {
                        "id": "marvel",
                        "name": "Marvel",
                        "category": "comics",
                        "description": "Heroes",
                        "characters": [
                            {
                                "id": "batman",
                                "name": "Batman",
                                "universe_id": "dc",
                                "visual_motifs": ["cowl"],
                                "iconic_props": ["cape"],
                                "color_cues": ["black"],
                                "pinterest_queries": ["batman ink"],
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "artists.json").write_text(
        json.dumps(
            {
                "artists": [
                    {
                        "id": "a1",
                        "name": "Artist 1",
                        "handle": "@a1",
                        "region": "USA",
                        "specialties": ["anime"],
                        "style_dna": {
                            "substyle": "anime",
                            "linework": "crisp",
                            "shading": "cel",
                            "color_palette": "bright",
                            "composition": "vertical",
                            "negative_space": "clean",
                            "contrast_notes": "high",
                            "skin_flow_notes": "follows muscle",
                        },
                        "inspiration_notes": "style only",
                        "default_reference_urls": [],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(CatalogError, match="declares universe_id"):
        load_catalog(tmp_path)


def test_load_catalog_rejects_duplicate_artist_ids(tmp_path: Path) -> None:
    (tmp_path / "universes.json").write_text(
        json.dumps(
            {
                "universes": [
                    {
                        "id": "marvel",
                        "name": "Marvel",
                        "category": "comics",
                        "description": "Heroes",
                        "characters": [
                            {
                                "id": "spider_man",
                                "name": "Spider-Man",
                                "universe_id": "marvel",
                                "visual_motifs": ["webs"],
                                "iconic_props": ["mask"],
                                "color_cues": ["red"],
                                "pinterest_queries": ["spider man"],
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    artist = {
        "id": "dup",
        "name": "Dup",
        "handle": "@dup",
        "region": "USA",
        "specialties": ["ink"],
        "style_dna": {
            "substyle": "ink",
            "linework": "bold",
            "shading": "none",
            "color_palette": "black",
            "composition": "centered",
            "negative_space": "wide",
            "contrast_notes": "sharp",
            "skin_flow_notes": "flat",
        },
        "inspiration_notes": "style only",
        "default_reference_urls": [],
    }
    (tmp_path / "artists.json").write_text(
        json.dumps({"artists": [artist, artist]}),
        encoding="utf-8",
    )

    with pytest.raises(CatalogError, match="Duplicate artist id"):
        load_catalog(tmp_path)


def test_load_catalog_rejects_duplicate_artist_handles(tmp_path: Path) -> None:
    (tmp_path / "universes.json").write_text(
        json.dumps(
            {
                "universes": [
                    {
                        "id": "marvel",
                        "name": "Marvel",
                        "category": "comics",
                        "description": "Heroes",
                        "characters": [
                            {
                                "id": "spider_man",
                                "name": "Spider-Man",
                                "universe_id": "marvel",
                                "visual_motifs": ["webs"],
                                "iconic_props": ["mask"],
                                "color_cues": ["red"],
                                "pinterest_queries": ["spider man"],
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    base_dna = {
        "substyle": "ink",
        "linework": "bold",
        "shading": "none",
        "color_palette": "black",
        "composition": "centered",
        "negative_space": "wide",
        "contrast_notes": "sharp",
        "skin_flow_notes": "flat",
    }
    artists = [
        {
            "id": "artist_one",
            "name": "One",
            "handle": "@SameHandle",
            "region": "USA",
            "specialties": ["ink"],
            "style_dna": base_dna,
            "inspiration_notes": "style only",
        },
        {
            "id": "artist_two",
            "name": "Two",
            "handle": "@samehandle",
            "region": "UK",
            "specialties": ["ink"],
            "style_dna": base_dna,
            "inspiration_notes": "style only",
        },
    ]
    (tmp_path / "artists.json").write_text(
        json.dumps({"artists": artists}),
        encoding="utf-8",
    )

    with pytest.raises(CatalogError, match="Duplicate artist handle"):
        load_catalog(tmp_path)
