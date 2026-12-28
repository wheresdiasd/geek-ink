"""Deterministic daily planner and idempotent batch runner."""

from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from geek_ink.catalog import Catalog, CatalogError, default_catalog_dir
from geek_ink.domain import (
    GenerationRequest,
    OutputMode,
    Placement,
    ReferenceImage,
    RunItemRecord,
    RunManifest,
    TattooBrief,
)
from geek_ink.gallery import build_index_gallery, build_run_gallery
from geek_ink.pinterest import IMAGE_EXTENSIONS
from geek_ink.prompt_engine import compile_prompt
from geek_ink.providers import ImageProvider, ProviderConfigError, ProviderRequestError

DEFAULT_PLACEMENTS: tuple[Placement, ...] = (
    "forearm",
    "upper_arm_sleeve",
    "calf",
    "shoulder_blade",
    "chest",
    "thigh",
)


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    tmp_path.replace(path)


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_bytes(data)
    tmp_path.replace(path)


def load_sample_refs(path: Path | None = None) -> dict[str, list[ReferenceImage]]:
    target = path if path is not None else default_catalog_dir() / "sample_pinterest_refs.json"
    if not target.is_file():
        return {}
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    entries = raw.get("references") if isinstance(raw, dict) else None
    if not isinstance(entries, dict):
        return {}

    result: dict[str, list[ReferenceImage]] = {}
    for char_id, refs in entries.items():
        if not isinstance(refs, list):
            continue
        parsed: list[ReferenceImage] = []
        for item in refs:
            try:
                parsed.append(ReferenceImage.model_validate(item))
            except ValidationError:
                continue
        if parsed:
            result[str(char_id)] = parsed
    return result


def load_prior_manifests(runs_dir: Path) -> list[RunManifest]:
    if not runs_dir.is_dir():
        return []
    manifests: list[RunManifest] = []
    for child in sorted(runs_dir.iterdir()):
        if not child.is_dir():
            continue
        manifest_path = child / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifests.append(
                RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
            )
        except (OSError, ValidationError):
            continue
    return manifests


def _local_dir_refs(folder: Path, role: str, source: str, limit: int = 2) -> list[ReferenceImage]:
    if not folder.is_dir():
        return []
    files = sorted(
        p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )
    refs: list[ReferenceImage] = []
    for file_path in files[:limit]:
        refs.append(
            ReferenceImage(
                role="subject" if role == "subject" else "style",
                source=source,
                label=file_path.stem.replace("_", " ").replace("-", " "),
                local_path=str(file_path.resolve()),
            )
        )
    return refs


def _resolve_subject_refs(
    character_id: str,
    character_name: str,
    sample_refs: dict[str, list[ReferenceImage]],
    refs_dir: Path | None,
) -> list[ReferenceImage]:
    if refs_dir is not None:
        cached = _local_dir_refs(refs_dir / "pinterest" / character_id, "subject", "local_cache")
        if cached:
            return cached
    if character_id in sample_refs:
        return list(sample_refs[character_id])
    return [
        ReferenceImage(
            role="subject",
            source="catalog_placeholder",
            label=f"{character_name} curated character motifs (no pin downloaded yet)",
        )
    ]


def _resolve_style_refs(
    artist_id: str,
    artist_name: str,
    artist_handle: str,
    refs_dir: Path | None,
) -> list[ReferenceImage]:
    if refs_dir is not None:
        local_artist_refs = _local_dir_refs(
            refs_dir / "artists" / artist_id,
            "style",
            "local_artist",
        )
        if local_artist_refs:
            return local_artist_refs
    return [
        ReferenceImage(
            role="style",
            source="style_dna_placeholder",
            label=f"{artist_name} ({artist_handle}) technique profile",
        )
    ]


def plan_daily_briefs(
    run_date: date,
    count: int,
    catalog: Catalog,
    prior_manifests: list[RunManifest] | None = None,
    output_mode: OutputMode = "flash_sheet",
    placements: list[Placement] | None = None,
    sample_refs: dict[str, list[ReferenceImage]] | None = None,
    refs_dir: Path | None = None,
) -> list[TattooBrief]:
    """Deterministically select balanced daily briefs maximizing universe and artist diversity."""
    if count <= 0:
        return []
    if not catalog.artists:
        raise CatalogError(
            "Cannot plan daily briefs: catalog/artists.json contains no artist profiles."
        )

    rng = random.Random(run_date.isoformat())
    recent_pairs: set[tuple[str, str]] = set()
    for manifest in (prior_manifests or [])[-14:]:
        for item in manifest.items:
            recent_pairs.add((item.character_id, item.artist_id))

    resolved_placements = list(placements) if placements else list(DEFAULT_PLACEMENTS)
    rng.shuffle(resolved_placements)
    samples = sample_refs if sample_refs is not None else load_sample_refs()

    universes = list(catalog.universes)
    rng.shuffle(universes)
    artists = list(catalog.artists)
    rng.shuffle(artists)

    universe_characters = {u.id: list(u.characters) for u in universes}
    for chars in universe_characters.values():
        rng.shuffle(chars)

    used_characters: set[str] = set()
    used_artists: set[str] = set()
    briefs: list[TattooBrief] = []

    for index in range(count):
        # Cycle through shuffled universes first so distinct universes appear before repeats.
        universe = universes[index % len(universes)]
        char_pool = universe_characters[universe.id]
        character = next(
            (c for c in char_pool if c.id not in used_characters),
            char_pool[(index // len(universes)) % len(char_pool)],
        )
        used_characters.add(character.id)

        # Pick an unused artist first, preferring one not paired with this character recently.
        available_artists = [a for a in artists if a.id not in used_artists] or artists
        artist = next(
            (a for a in available_artists if (character.id, a.id) not in recent_pairs),
            available_artists[0],
        )
        used_artists.add(artist.id)

        placement = resolved_placements[index % len(resolved_placements)]
        date_str = run_date.isoformat()
        brief_id = f"{date_str}-{character.id}-{artist.id}"

        subject_refs = _resolve_subject_refs(character.id, character.name, samples, refs_dir)
        style_refs = _resolve_style_refs(artist.id, artist.name, artist.handle, refs_dir)

        briefs.append(
            TattooBrief(
                brief_id=brief_id,
                date=date_str,
                character=character,
                universe=universe,
                artist=artist,
                placement=placement,
                output_mode=output_mode,
                subject_refs=subject_refs,
                style_refs=style_refs,
            )
        )

    return briefs


def run_daily_batch(
    run_date: date,
    count: int,
    provider: ImageProvider,
    catalog: Catalog,
    runs_dir: Path = Path("runs"),
    output_mode: OutputMode = "flash_sheet",
    force: bool = False,
    resolution: str = "1K",
    refs_dir: Path | None = None,
    sample_refs_path: Path | None = None,
) -> RunManifest:
    """Execute an idempotent daily batch, writing assets, manifest.json, and HTML galleries."""
    date_str = run_date.isoformat()
    run_dir = runs_dir / date_str
    run_dir.mkdir(parents=True, exist_ok=True)

    prior_manifests = [m for m in load_prior_manifests(runs_dir) if m.date < date_str]
    current_manifest_path = run_dir / "manifest.json"
    prior_status_by_brief: dict[str, RunItemRecord] = {}
    if current_manifest_path.is_file():
        try:
            existing = RunManifest.model_validate_json(
                current_manifest_path.read_text(encoding="utf-8")
            )
            prior_status_by_brief = {item.brief_id: item for item in existing.items}
        except (OSError, ValidationError):
            prior_status_by_brief = {}

    sample_refs = load_sample_refs(sample_refs_path)
    briefs = plan_daily_briefs(
        run_date=run_date,
        count=count,
        catalog=catalog,
        prior_manifests=prior_manifests,
        output_mode=output_mode,
        sample_refs=sample_refs,
        refs_dir=refs_dir,
    )

    records: list[RunItemRecord] = []
    total_cost = 0.0

    for brief in briefs:
        item_dir = run_dir / "items" / brief.brief_id
        item_dir.mkdir(parents=True, exist_ok=True)

        compiled = compile_prompt(brief)
        prompt_path = item_dir / "prompt.txt"
        whisk_path = item_dir / "whisk_pack.json"
        meta_path = item_dir / "metadata.json"
        output_path = item_dir / "output.png"

        _write_text_atomic(prompt_path, compiled.universal_prompt)
        _write_text_atomic(
            whisk_path,
            json.dumps(
                {
                    "brief_id": brief.brief_id,
                    "subject": compiled.whisk_subject,
                    "scene": compiled.whisk_scene,
                    "style": compiled.whisk_style,
                    "negative_constraints": compiled.negative_constraints,
                },
                indent=2,
            ),
        )
        _write_text_atomic(
            meta_path,
            json.dumps(
                {
                    "brief_id": brief.brief_id,
                    "date": brief.date,
                    "character_id": brief.character.id,
                    "character_name": brief.character.name,
                    "universe_id": brief.universe.id,
                    "universe_name": brief.universe.name,
                    "artist_id": brief.artist.id,
                    "artist_name": brief.artist.name,
                    "artist_handle": brief.artist.handle,
                    "placement": brief.placement,
                    "output_mode": brief.output_mode,
                    "style_dna": brief.artist.style_dna.model_dump(),
                    "subject_refs": [ref.model_dump() for ref in brief.subject_refs],
                    "style_refs": [ref.model_dump() for ref in brief.style_refs],
                    "lint_issues": [issue.model_dump() for issue in compiled.lint_issues],
                    "negative_constraints": compiled.negative_constraints,
                },
                indent=2,
            ),
        )

        prior_item = prior_status_by_brief.get(brief.brief_id)
        already_done = (
            output_path.is_file()
            and output_path.stat().st_size > 0
            and (prior_item is None or prior_item.status in {"completed", "skipped"})
        )

        if already_done and not force:
            records.append(
                RunItemRecord(
                    brief_id=brief.brief_id,
                    character_id=brief.character.id,
                    universe_id=brief.universe.id,
                    artist_id=brief.artist.id,
                    placement=brief.placement,
                    output_mode=brief.output_mode,
                    status="skipped",
                    provider=prior_item.provider if prior_item else provider.name,
                    model=prior_item.model if prior_item else provider.default_model,
                    estimated_cost_usd=0.0,
                    output_image=str(output_path),
                    prompt_file=str(prompt_path),
                    whisk_file=str(whisk_path),
                    metadata_file=str(meta_path),
                    reused=True,
                )
            )
            continue

        gen_request = GenerationRequest(
            brief=brief,
            compiled=compiled,
            resolution=resolution,
            aspect_ratio="3:4",
            output_path=str(output_path),
        )
        try:
            result = provider.generate(gen_request)
            _write_bytes_atomic(output_path, result.image_bytes)
            total_cost += result.estimated_cost_usd
            records.append(
                RunItemRecord(
                    brief_id=brief.brief_id,
                    character_id=brief.character.id,
                    universe_id=brief.universe.id,
                    artist_id=brief.artist.id,
                    placement=brief.placement,
                    output_mode=brief.output_mode,
                    status="completed",
                    provider=result.provider,
                    model=result.model,
                    estimated_cost_usd=result.estimated_cost_usd,
                    output_image=str(output_path),
                    prompt_file=str(prompt_path),
                    whisk_file=str(whisk_path),
                    metadata_file=str(meta_path),
                    reused=False,
                )
            )
        except (ProviderConfigError, ProviderRequestError, RuntimeError) as exc:
            records.append(
                RunItemRecord(
                    brief_id=brief.brief_id,
                    character_id=brief.character.id,
                    universe_id=brief.universe.id,
                    artist_id=brief.artist.id,
                    placement=brief.placement,
                    output_mode=brief.output_mode,
                    status="failed",
                    provider=provider.name,
                    model=provider.default_model,
                    estimated_cost_usd=0.0,
                    output_image=None,
                    prompt_file=str(prompt_path),
                    whisk_file=str(whisk_path),
                    metadata_file=str(meta_path),
                    error=str(exc),
                    reused=False,
                )
            )

    manifest = RunManifest(
        date=date_str,
        provider=provider.name,
        count_requested=count,
        total_estimated_cost_usd=round(total_cost, 6),
        items=records,
    )
    _write_text_atomic(current_manifest_path, manifest.model_dump_json(indent=2))
    build_run_gallery(run_dir, manifest=manifest)
    build_index_gallery(runs_dir)
    return manifest
