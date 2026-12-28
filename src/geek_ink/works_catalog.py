"""Boundary loaders and catalog validators for artist works and candidate image pools."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from geek_ink.catalog import Catalog, default_catalog_dir
from geek_ink.domain import ArtistWork, CharacterCandidateImage


class WorksCatalogError(ValueError):
    """Raised when artist works or candidate pool manifests are missing or invalid."""


def _read_json_list(path: Path, key: str) -> list[object]:
    if not path.is_file():
        raise WorksCatalogError(f"Manifest file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorksCatalogError(f"Invalid JSON in {path}: {exc}") from exc

    if isinstance(raw, dict) and key in raw and isinstance(raw[key], list):
        return list(raw[key])
    if isinstance(raw, list):
        return list(raw)
    raise WorksCatalogError(f"Expected a JSON list or object containing '{key}' in {path}")


def _resolve_relative_path(raw_path: str, base_dir: Path) -> str:
    path = Path(raw_path)
    if path.is_absolute():
        return str(path)
    return str((base_dir / path).resolve())


def load_artist_works(
    catalog: Catalog,
    works_path: Path | None = None,
    works_dir: Path | None = None,
) -> list[ArtistWork]:
    """Load, validate against catalog IDs, and resolve image paths for artist works."""
    target = works_path if works_path is not None else default_catalog_dir() / "artist_works.json"
    raw_works = _read_json_list(target, "works")

    try:
        parsed_works = [ArtistWork.model_validate(item) for item in raw_works]
    except ValidationError as exc:
        raise WorksCatalogError(f"Invalid artist work entry in {target}: {exc}") from exc

    valid_artists = {artist.id for artist in catalog.artists}
    valid_universes = {universe.id for universe in catalog.universes}
    valid_characters = {char.id for char in catalog.all_characters()}

    seen_work_ids: set[str] = set()
    resolved_works: list[ArtistWork] = []
    base_dir = target.resolve().parent

    for work in parsed_works:
        if work.work_id in seen_work_ids:
            raise WorksCatalogError(f"Duplicate work_id: {work.work_id}")
        seen_work_ids.add(work.work_id)

        if work.artist_id not in valid_artists:
            raise WorksCatalogError(
                f"Work '{work.work_id}' references unknown artist_id '{work.artist_id}'"
            )

        bad_universes = [uid for uid in work.universe_tags if uid not in valid_universes]
        if bad_universes:
            raise WorksCatalogError(
                f"Work '{work.work_id}' references unknown universe_tags: "
                f"{', '.join(bad_universes)}"
            )

        bad_characters = [cid for cid in work.character_tags if cid not in valid_characters]
        if bad_characters:
            raise WorksCatalogError(
                f"Work '{work.work_id}' references unknown character_tags: "
                f"{', '.join(bad_characters)}"
            )

        image_path = (
            _resolve_relative_path(work.image_path, base_dir)
            if work.image_path
            else None
        )
        if works_dir is not None:
            for ext in (".png", ".jpg"):
                candidate = works_dir / f"{work.work_id}{ext}"
                if candidate.is_file():
                    image_path = str(candidate.resolve())
                    break

        if image_path != work.image_path:
            work = work.model_copy(update={"image_path": image_path})
        resolved_works.append(work)

    return resolved_works


def load_candidate_pool(candidates_manifest: Path) -> list[CharacterCandidateImage]:
    """Load character candidate images from a JSON manifest file or containing directory."""
    manifest_path = (
        candidates_manifest / "candidates.json"
        if candidates_manifest.is_dir()
        else candidates_manifest
    )
    raw_candidates = _read_json_list(manifest_path, "candidates")

    try:
        parsed = [CharacterCandidateImage.model_validate(item) for item in raw_candidates]
    except ValidationError as exc:
        raise WorksCatalogError(
            f"Invalid candidate pool entry in {manifest_path}: {exc}"
        ) from exc

    base_dir = manifest_path.resolve().parent
    seen_ids: set[str] = set()
    resolved: list[CharacterCandidateImage] = []

    for cand in parsed:
        if cand.image_id in seen_ids:
            raise WorksCatalogError(f"Duplicate candidate image_id: {cand.image_id}")
        seen_ids.add(cand.image_id)

        if cand.image_path:
            resolved_path = _resolve_relative_path(cand.image_path, base_dir)
            if resolved_path != cand.image_path:
                cand = cand.model_copy(update={"image_path": resolved_path})
        resolved.append(cand)

    return resolved
