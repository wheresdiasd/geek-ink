"""Boundary loader and validator for universe and artist JSON catalogs."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from geek_ink.domain import ArtistStyleProfile, CharacterSpec, DomainModel, Universe


class CatalogError(ValueError):
    """Raised when catalog JSON files are missing, malformed, or inconsistent."""


class Catalog(DomainModel):
    universes: tuple[Universe, ...]
    artists: tuple[ArtistStyleProfile, ...]

    def all_characters(self) -> list[CharacterSpec]:
        return [char for universe in self.universes for char in universe.characters]

    def get_universe(self, universe_id: str) -> Universe:
        for universe in self.universes:
            if universe.id == universe_id:
                return universe
        raise CatalogError(f"Unknown universe id: {universe_id}")

    def get_character(self, character_id: str) -> CharacterSpec:
        for universe in self.universes:
            for character in universe.characters:
                if character.id == character_id:
                    return character
        raise CatalogError(f"Unknown character id: {character_id}")

    def get_artist(self, artist_id: str) -> ArtistStyleProfile:
        for artist in self.artists:
            if artist.id == artist_id:
                return artist
        raise CatalogError(f"Unknown artist id: {artist_id}")


def default_catalog_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "catalog"


def _read_json_list(path: Path, key: str) -> list[object]:
    if not path.is_file():
        raise CatalogError(f"Catalog file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"Invalid JSON in {path}: {exc}") from exc

    if isinstance(raw, dict) and key in raw and isinstance(raw[key], list):
        return list(raw[key])
    if isinstance(raw, list):
        return list(raw)
    raise CatalogError(f"Expected a JSON list or object containing '{key}' in {path}")


def _validate_catalog(
    universes: list[Universe],
    artists: list[ArtistStyleProfile],
) -> Catalog:
    seen_universes: set[str] = set()
    seen_characters: set[str] = set()
    seen_artists: set[str] = set()
    seen_handles: set[str] = set()

    for universe in universes:
        if universe.id in seen_universes:
            raise CatalogError(f"Duplicate universe id: {universe.id}")
        seen_universes.add(universe.id)

        for character in universe.characters:
            if character.universe_id != universe.id:
                raise CatalogError(
                    f"Character '{character.id}' declares universe_id '{character.universe_id}' "
                    f"inside universe '{universe.id}'"
                )
            if character.id in seen_characters:
                raise CatalogError(f"Duplicate character id: {character.id}")
            seen_characters.add(character.id)

    for artist in artists:
        if artist.id in seen_artists:
            raise CatalogError(f"Duplicate artist id: {artist.id}")
        seen_artists.add(artist.id)
        normalized_handle = artist.handle.lower()
        if normalized_handle in seen_handles:
            raise CatalogError(f"Duplicate artist handle: {artist.handle}")
        seen_handles.add(normalized_handle)

    if not universes:
        raise CatalogError("Catalog must define at least one universe")
    if not artists:
        raise CatalogError("Catalog must define at least one artist profile")

    return Catalog(universes=tuple(universes), artists=tuple(artists))


def load_catalog(catalog_dir: Path | None = None) -> Catalog:
    base_dir = catalog_dir if catalog_dir is not None else default_catalog_dir()
    universes_path = base_dir / "universes.json"
    artists_path = base_dir / "artists.json"

    raw_universes = _read_json_list(universes_path, "universes")
    raw_artists = _read_json_list(artists_path, "artists")

    try:
        universes = [Universe.model_validate(item) for item in raw_universes]
    except ValidationError as exc:
        raise CatalogError(f"Invalid universe catalog entry: {exc}") from exc

    try:
        artists = [ArtistStyleProfile.model_validate(item) for item in raw_artists]
    except ValidationError as exc:
        raise CatalogError(f"Invalid artist catalog entry: {exc}") from exc

    return _validate_catalog(universes, artists)
