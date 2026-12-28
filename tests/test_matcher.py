"""Behavioral tests for character matching and user-pinnable artist suggestions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from geek_ink.catalog import CatalogError, load_catalog
from geek_ink.domain import ArtistWork, TattooIdea
from geek_ink.matcher import match_character, resolve_artist_selection, suggest_artists
from tests.fixture_catalog import load_fixture_catalog


@pytest.mark.parametrize(
    "prompt",
    [
        "Spider-Man gritty forearm",
        "spider_man gritty forearm",
        "spiderman gritty forearm",
        "Spider Man gritty forearm",
    ],
)
def test_match_character_handles_hyphen_underscore_and_compact_variants(prompt: str) -> None:
    catalog = load_catalog()
    result = match_character(TattooIdea(prompt=prompt), catalog)
    assert result.character.id == "spider_man"
    assert result.universe.id == "marvel"
    assert result.score >= 10.0
    assert any(term.startswith("name:") for term in result.matched_terms)


@pytest.mark.parametrize(
    ("prompt", "expected_character_id"),
    [
        ("Link hero forearm tattoo", "link_majoras_mask"),
        ("Majora's Mask tribal ornament", "link_majoras_mask"),
        ("Princess Mononoke forest piece", "princess_mononoke"),
        ("San wolf mask forest spirit", "princess_mononoke"),
        ("Space Marine pauldrons sleeve", "space_marine"),
        ("Warhammer 40K grimdark helmet", "space_marine"),
    ],
)
def test_match_character_handles_slash_and_parenthetical_aliases(
    prompt: str,
    expected_character_id: str,
) -> None:
    catalog = load_catalog()
    result = match_character(TattooIdea(prompt=prompt), catalog)
    assert result.character.id == expected_character_id
    assert result.score >= 10.0


def test_match_character_unmatched_prompt_falls_back_cleanly() -> None:
    catalog = load_catalog()
    result = match_character(TattooIdea(prompt="xyzzqwert blorple unknown motif"), catalog)
    assert result.character.id == catalog.universes[0].characters[0].id
    assert result.universe.id == catalog.universes[0].id
    assert result.score == 0.0
    assert result.matched_terms == []


def test_match_character_empty_prompt_falls_back_cleanly() -> None:
    catalog = load_catalog()
    result = match_character(TattooIdea(prompt=""), catalog)
    assert result.character.id == catalog.universes[0].characters[0].id
    assert result.score == 0.0


def test_suggest_artists_ranks_comic_grit_top_for_gritty_comic_spider_man() -> None:
    catalog = load_fixture_catalog()
    idea = TattooIdea(
        prompt="Gritty comic ink Spider-Man with halftone chiaroscuro and crimson accent",
        placement="forearm",
    )
    char_match = match_character(idea, catalog)
    suggestions = suggest_artists(idea, char_match, catalog, top_k=3)

    assert len(suggestions) == 3
    assert suggestions[0].artist.id == "fixture_comic_grit"
    assert suggestions[0].breakdown.style_mood_score > 0.75
    assert suggestions[0].breakdown.color_mode_score == 1.0

    for item in suggestions:
        b = item.breakdown
        assert 0.0 <= b.style_mood_score <= 1.0
        assert 0.0 <= b.universe_affinity_score <= 1.0
        assert 0.0 <= b.placement_scale_score <= 1.0
        assert 0.0 <= b.color_mode_score <= 1.0
        expected_total = round(
            0.45 * b.style_mood_score
            + 0.25 * b.universe_affinity_score
            + 0.15 * b.placement_scale_score
            + 0.15 * b.color_mode_score,
            4,
        )
        assert b.total_score == expected_total


def test_disney_stitch_does_not_match_embroidery_patch_artist() -> None:
    catalog = load_fixture_catalog()
    idea = TattooIdea(prompt="Stitch hibiscus mischievous grin", placement="forearm")
    char_match = match_character(idea, catalog)
    assert char_match.character.id == "stitch"

    suggestions = suggest_artists(idea, char_match, catalog, top_k=3)
    assert "fixture_patch_stitch" not in [item.artist.id for item in suggestions]

    pinned = resolve_artist_selection(
        idea.model_copy(update={"pinned_artist_id": "fixture_patch_stitch"}),
        char_match,
        catalog,
    )
    assert pinned.selected.breakdown.style_mood_score == 0.0
    assert "artist_character:stitch" not in pinned.selected.matched_signals


def test_suggest_artists_boosts_artist_with_tagged_portfolio_work() -> None:
    catalog = load_fixture_catalog()
    idea = TattooIdea(prompt="Spider-Man dynamic pose", placement="forearm")
    char_match = match_character(idea, catalog)

    without_works = resolve_artist_selection(
        idea.model_copy(update={"pinned_artist_id": "fixture_comic_panel"}),
        char_match,
        catalog,
        works=None,
    )
    work = ArtistWork(
        work_id="w1",
        artist_id="fixture_comic_panel",
        title="Spider-Man Splash Page",
        universe_tags=["marvel"],
        character_tags=["spider_man"],
        composition_type="panel_collage",
        palette_mode="duotone_accent",
        placement="forearm",
        tattoo_technique_tags=["halftone"],
    )
    with_works = resolve_artist_selection(
        idea.model_copy(update={"pinned_artist_id": "fixture_comic_panel"}),
        char_match,
        catalog,
        works=[work],
    )
    assert (
        with_works.selected.breakdown.universe_affinity_score
        > without_works.selected.breakdown.universe_affinity_score
    )
    assert "portfolio_character:spider_man" in with_works.selected.matched_signals


def test_resolve_artist_selection_supports_unpinned_pinned_and_unknown_artist() -> None:
    catalog = load_fixture_catalog()
    base_idea = TattooIdea(
        prompt="Gritty comic ink Spider-Man with halftone chiaroscuro and crimson accent",
        placement="forearm",
    )
    char_match = match_character(base_idea, catalog)

    unpinned = resolve_artist_selection(base_idea, char_match, catalog, top_k=3)
    assert unpinned.pinned is False
    assert unpinned.selected == unpinned.suggestions[0]
    assert len(unpinned.suggestions) == 3

    pinned_idea = base_idea.model_copy(update={"pinned_artist_id": "fixture_patch_stitch"})
    pinned = resolve_artist_selection(pinned_idea, char_match, catalog, top_k=3)
    assert pinned.pinned is True
    assert pinned.selected.artist.id == "fixture_patch_stitch"
    assert len(pinned.suggestions) == 3
    assert pinned.suggestions[0].artist.id == "fixture_comic_grit"

    with pytest.raises(CatalogError):
        resolve_artist_selection(
            base_idea.model_copy(update={"pinned_artist_id": "unknown_artist"}),
            char_match,
            catalog,
        )


def test_resolve_artist_selection_rejects_empty_artist_catalog() -> None:
    catalog = load_catalog()
    idea = TattooIdea(prompt="Spider-Man forearm", placement="forearm")
    char_match = match_character(idea, catalog)
    with pytest.raises(CatalogError, match="No artist style profiles"):
        resolve_artist_selection(idea, char_match, catalog)


def test_suggest_artists_is_deterministic_and_validates_top_k() -> None:
    catalog = load_fixture_catalog()
    idea = TattooIdea(prompt="Guts dark blackwork engraving", placement="forearm")
    char_match = match_character(idea, catalog)

    first = suggest_artists(idea, char_match, catalog, top_k=5)
    second = suggest_artists(idea, char_match, catalog, top_k=5)
    assert first == second

    with pytest.raises(ValueError, match="top_k"):
        suggest_artists(idea, char_match, catalog, top_k=0)


def test_new_domain_models_are_frozen_and_forbid_extra_fields() -> None:
    idea = TattooIdea(prompt="Batman forearm")
    with pytest.raises(ValidationError):
        idea.prompt = "Joker"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        TattooIdea.model_validate({"prompt": "Batman", "extra_field": 123})
