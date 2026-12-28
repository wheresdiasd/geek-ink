"""End-to-end 5-stage tattoo execution orchestrator."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from geek_ink.catalog import Catalog
from geek_ink.cli_generators import (
    generate_image_with_agy_cli,
    generate_image_with_claude_cli,
    refine_prompt_with_claude_cli,
)
from geek_ink.domain import (
    ArtistWork,
    CharacterCandidateImage,
    ExecutionPlan,
    ExecutionResult,
    GenerationRequest,
    ReferenceImage,
    TattooBrief,
    TattooIdea,
)
from geek_ink.execution_report import build_execution_report
from geek_ink.matcher import match_character, resolve_artist_selection
from geek_ink.prompt_engine import compile_execution_prompt
from geek_ink.providers import get_provider
from geek_ink.selector import select_artist_works, select_diverse_character_refs

_HTTP_PROVIDERS = frozenset({"stub", "gemini", "fal", "bfl", "modal"})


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


def execute_tattoo_idea(
    idea: TattooIdea,
    catalog: Catalog,
    works: list[ArtistWork],
    candidates: list[CharacterCandidateImage],
    output_dir: Path,
    generator: str = "stub",
    execution_id: str | None = None,
    resolution: str = "1K",
    aspect_ratio: str = "3:4",
) -> ExecutionResult:
    """Run Stages 1-5 for a single TattooIdea, persisting plan artifacts before generation."""
    character_match = match_character(idea, catalog)
    artist_selection = resolve_artist_selection(
        idea,
        character_match,
        catalog,
        works=works,
        top_k=3,
    )
    selected_chars, rejected_dups, sim_matrix = select_diverse_character_refs(
        idea,
        character_match,
        candidates,
        k=5,
    )
    selected_works = select_artist_works(
        idea,
        character_match,
        artist_selection,
        selected_chars,
        works,
        k=3,
        catalog=catalog,
    )
    compiled = compile_execution_prompt(
        idea,
        character_match,
        artist_selection,
        selected_chars,
        selected_works,
    )

    today_str = date.today().isoformat()
    exec_id = execution_id or (
        f"{today_str}-{character_match.character.id}-{artist_selection.selected.artist.id}"
    )
    plan = ExecutionPlan(
        execution_id=exec_id,
        idea=idea,
        character_match=character_match,
        artist_selection=artist_selection,
        candidate_pool_size=len(candidates),
        selected_character_images=selected_chars,
        rejected_near_duplicates=rejected_dups,
        character_similarity_matrix=sim_matrix,
        selected_artist_works=selected_works,
        compiled_prompt=compiled,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = output_dir / "prompt.txt"
    whisk_path = output_dir / "whisk_pack.json"
    plan_path = output_dir / "plan.json"

    _write_text_atomic(prompt_path, compiled.universal_prompt)
    _write_text_atomic(
        whisk_path,
        json.dumps(
            {
                "execution_id": exec_id,
                "subject": compiled.whisk_subject,
                "scene": compiled.whisk_scene,
                "style": compiled.whisk_style,
                "negative_constraints": compiled.negative_constraints,
            },
            indent=2,
        ),
    )
    _write_text_atomic(plan_path, plan.model_dump_json(indent=2))

    subject_paths = [
        Path(item.candidate.image_path)
        for item in selected_chars
        if item.candidate.image_path and Path(item.candidate.image_path).is_file()
    ]
    style_paths = [
        Path(item.work.image_path)
        for item in selected_works
        if item.work.image_path and Path(item.work.image_path).is_file()
    ]

    output_path = output_dir / "output.png"
    refined_brief_path: Path | None = None
    refined_brief_text: str | None = None
    model_name = generator

    try:
        if generator in _HTTP_PROVIDERS:
            brief = TattooBrief(
                brief_id=exec_id,
                date=today_str,
                character=character_match.character,
                universe=character_match.universe,
                artist=artist_selection.selected.artist,
                placement=idea.placement,
                output_mode=idea.output_mode,
                subject_refs=[
                    ReferenceImage(
                        role="subject",
                        source=item.candidate.source,
                        label=item.candidate.caption or item.candidate.image_id,
                        local_path=item.candidate.image_path or None,
                        source_url=item.candidate.source_url or None,
                    )
                    for item in selected_chars
                ],
                style_refs=[
                    ReferenceImage(
                        role="style",
                        source="artist_work",
                        label=item.work.title,
                        local_path=item.work.image_path,
                        source_url=item.work.source_url,
                    )
                    for item in selected_works
                ],
            )
            gen_request = GenerationRequest(
                brief=brief,
                compiled=compiled,
                resolution=resolution,
                aspect_ratio=aspect_ratio,
                output_path=str(output_path),
            )
            provider = get_provider(generator)
            model_name = provider.default_model
            gen_result = provider.generate(gen_request)
            _write_bytes_atomic(output_path, gen_result.image_bytes)
            model_name = gen_result.model
        elif generator == "claude+agy":
            refined_brief_text = refine_prompt_with_claude_cli(
                compiled.universal_prompt,
                subject_paths,
                style_paths,
            )
            refined_brief_path = output_dir / "refined_brief.txt"
            _write_text_atomic(refined_brief_path, refined_brief_text)
            generate_image_with_agy_cli(
                refined_brief_text,
                subject_paths,
                style_paths,
                output_path,
            )
            model_name = "claude+agy"
        elif generator == "agy":
            generate_image_with_agy_cli(
                compiled.universal_prompt,
                subject_paths,
                style_paths,
                output_path,
            )
            model_name = "agy"
        elif generator == "claude":
            generate_image_with_claude_cli(
                compiled.universal_prompt,
                subject_paths,
                style_paths,
                output_path,
            )
            model_name = "claude"
        else:
            raise ValueError(
                f"Unknown generator '{generator}'. "
                "Supported generators: stub, gemini, fal, bfl, modal, agy, claude, claude+agy"
            )
    except Exception as exc:
        if generator in (*_HTTP_PROVIDERS, "agy", "claude", "claude+agy"):
            build_execution_report(
                plan=plan,
                output_dir=output_dir,
                generator=generator,
                model=model_name,
                output_image_name=output_path.name,
                refined_brief_text=refined_brief_text,
                generation_error=str(exc),
            )
        raise

    report_path = build_execution_report(
        plan=plan,
        output_dir=output_dir,
        generator=generator,
        model=model_name,
        output_image_name=output_path.name,
        refined_brief_text=refined_brief_text,
    )
    comparison_path = output_dir / "comparison.png"

    return ExecutionResult(
        plan=plan,
        generator=generator,
        model=model_name,
        output_image=str(output_path),
        report_html=str(report_path),
        comparison_image=str(comparison_path) if comparison_path.is_file() else None,
        plan_json=str(plan_path),
        prompt_file=str(prompt_path),
        refined_brief_file=str(refined_brief_path) if refined_brief_path else None,
    )
