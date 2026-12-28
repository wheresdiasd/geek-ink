"""Thin argparse CLI shell for Geek Ink."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from geek_ink.catalog import CatalogError, load_catalog
from geek_ink.domain import OutputMode, Placement, ReferenceImage, TattooBrief
from geek_ink.gallery import build_index_gallery, build_run_gallery
from geek_ink.pinterest import (
    PinterestConfigError,
    PinterestRequestError,
    download_reference,
    get_pinterest_source,
)
from geek_ink.pipeline import run_daily_batch
from geek_ink.prompt_engine import compile_prompt
from geek_ink.providers import (
    PROVIDER_SUMMARIES,
    ProviderConfigError,
    ProviderRequestError,
    get_provider,
)


def _parse_date(raw: str | None) -> date:
    if not raw:
        return date.today()
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid date '{raw}'. Use YYYY-MM-DD.") from exc


def _ref_from_arg(value: str, role: str) -> ReferenceImage:
    is_url = value.startswith(("http://", "https://"))
    return ReferenceImage(
        role="subject" if role == "subject" else "style",
        source="cli_url" if is_url else "cli_local",
        label=Path(value).name if not is_url else value,
        local_path=None if is_url else value,
        source_url=value if is_url else None,
    )


def _cmd_providers() -> int:
    print(
        f"{'Provider':<10} {'Env Key':<16} {'Set':<5} "
        f"{'1K':<8} {'2K':<8} {'4K':<8} {'4/day(1K)':<10}"
    )
    print("-" * 74)
    for summary in PROVIDER_SUMMARIES:
        if summary.env_var is None:
            env_label = "(none)"
            configured = "yes"
        else:
            env_label = summary.env_var
            configured = "yes" if os.environ.get(summary.env_var, "").strip() else "no"
        c1 = summary.costs["1K"]
        c2 = summary.costs["2K"]
        c4 = summary.costs["4K"]
        print(
            f"{summary.name:<10} {env_label:<16} {configured:<5} "
            f"${c1:<7.4f} ${c2:<7.4f} ${c4:<7.4f} ${c1 * 4:<9.4f}"
        )
    print()
    print(
        "Google AI Ultra developer credits: $40/mo (5x tier) or $100/mo (20x tier) "
        "claimable in Google AI Studio for Gemini Image API calls."
    )
    return 0


def _cmd_catalog_list(
    show_universes: bool,
    show_artists: bool,
    category: str | None = None,
) -> int:
    catalog = load_catalog()
    list_all = not show_universes and not show_artists
    if list_all or show_universes:
        print("Universes and characters:")
        for universe in catalog.universes:
            print(f"  {universe.id} ({universe.name}, {universe.category})")
            for char in universe.characters:
                print(f"    - {char.id}: {char.name}")
    if list_all or show_artists:
        if list_all:
            print()
        artists = (
            [a for a in catalog.artists if a.category == category]
            if category
            else list(catalog.artists)
        )
        header = (
            f"Artist style profiles ({len(artists)}, category={category}):"
            if category
            else f"Artist style profiles ({len(artists)}):"
        )
        print(header)
        for artist in artists:
            url_suffix = f" | {artist.instagram_url}" if artist.instagram_url else ""
            print(
                f"  {artist.id}: {artist.name} ({artist.handle}, {artist.region}, "
                f"{artist.category}){url_suffix}"
            )
    return 0


def _cmd_pinterest_fetch(args: argparse.Namespace) -> int:
    source = get_pinterest_source(args.source)
    pins = source.fetch(args.target, limit=args.limit)
    if args.download:
        dest_dir = Path(args.dest_dir)
        refs = [download_reference(pin, dest_dir) for pin in pins]
        print(json.dumps([ref.model_dump() for ref in refs], indent=2))
    else:
        print(json.dumps([pin.model_dump() for pin in pins], indent=2))
    return 0


def _cmd_prompt_compile(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    character = catalog.get_character(args.character)
    universe = catalog.get_universe(character.universe_id)
    artist = catalog.get_artist(args.artist)

    subject_refs = [_ref_from_arg(val, "subject") for val in (args.subject_ref or [])]
    style_refs = [_ref_from_arg(val, "style") for val in (args.style_ref or [])]
    placement: Placement = args.placement
    mode: OutputMode = args.mode

    brief = TattooBrief(
        brief_id=f"manual-{character.id}-{artist.id}",
        date=date.today().isoformat(),
        character=character,
        universe=universe,
        artist=artist,
        placement=placement,
        output_mode=mode,
        subject_refs=subject_refs,
        style_refs=style_refs,
    )
    compiled = compile_prompt(brief)
    if args.json:
        print(compiled.model_dump_json(indent=2))
    else:
        print(compiled.universal_prompt)
        print("\n--- Negative constraints ---")
        for item in compiled.negative_constraints:
            print(f"- {item}")
        if compiled.lint_issues:
            print("\n--- Lint issues ---")
            for issue in compiled.lint_issues:
                print(f"- [{issue.severity}] {issue.code}: {issue.message}")
    return 0


def _cmd_daily(args: argparse.Namespace) -> int:
    run_date = _parse_date(args.date)
    catalog = load_catalog()
    provider = get_provider(args.provider)
    runs_dir = Path(args.runs_dir)
    refs_dir = Path("references") if Path("references").is_dir() else None
    mode: OutputMode = args.mode

    manifest = run_daily_batch(
        run_date=run_date,
        count=args.count,
        provider=provider,
        catalog=catalog,
        runs_dir=runs_dir,
        output_mode=mode,
        force=args.force,
        resolution=args.resolution,
        refs_dir=refs_dir,
    )
    print(
        f"Run {manifest.date} ({manifest.provider}): "
        f"{len(manifest.items)} items, total=${manifest.total_estimated_cost_usd:.4f}"
    )
    for item in manifest.items:
        suffix = " (reused)" if item.reused else ""
        print(f"  - {item.brief_id}: {item.status}{suffix}")
    print(f"Gallery: {runs_dir / manifest.date / 'gallery.html'}")
    print(f"Index:   {runs_dir / 'index.html'}")
    return 0


def _cmd_gallery_build(args: argparse.Namespace) -> int:
    runs_dir = Path(args.runs_dir)
    built = 0
    if runs_dir.is_dir():
        for child in sorted(runs_dir.iterdir()):
            if child.is_dir() and (child / "manifest.json").is_file():
                build_run_gallery(child)
                built += 1
    index_path = build_index_gallery(runs_dir)
    print(f"Built {built} daily galleries and {index_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="geek-ink",
        description="Generate multi-reference geek tattoo ideas and static daily galleries.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("providers", help="Show image provider configuration and cost estimates.")

    catalog_p = sub.add_parser("catalog", help="Inspect universes, characters, and artist styles.")
    catalog_sub = catalog_p.add_subparsers(dest="catalog_cmd", required=True)
    cat_list = catalog_sub.add_parser("list", help="List catalog entries.")
    cat_list.add_argument("--universes", action="store_true", help="List universes and characters.")
    cat_list.add_argument("--artists", action="store_true", help="List artist style profiles.")
    cat_list.add_argument(
        "--category",
        help="Filter artist style profiles by category.",
    )

    pin_p = sub.add_parser("pinterest", help="Fetch or download Pinterest reference images.")
    pin_sub = pin_p.add_subparsers(dest="pinterest_cmd", required=True)
    pin_fetch = pin_sub.add_parser("fetch", help="Fetch pins from a configured source.")
    pin_fetch.add_argument(
        "--source",
        required=True,
        choices=["rss", "serpapi", "api_v5", "local"],
    )
    pin_fetch.add_argument(
        "--target",
        required=True,
        help="RSS URL, search query, board id, or path.",
    )
    pin_fetch.add_argument("--limit", type=int, default=10)
    pin_fetch.add_argument("--download", action="store_true")
    pin_fetch.add_argument("--dest-dir", default="references/pinterest")

    prompt_p = sub.add_parser("prompt", help="Compile multi-reference tattoo prompts.")
    prompt_sub = prompt_p.add_subparsers(dest="prompt_cmd", required=True)
    prompt_compile = prompt_sub.add_parser("compile", help="Compile a single tattoo brief.")
    prompt_compile.add_argument("--character", required=True)
    prompt_compile.add_argument("--artist", required=True)
    prompt_compile.add_argument(
        "--placement",
        default="forearm",
        choices=["forearm", "upper_arm_sleeve", "calf", "shoulder_blade", "chest", "thigh"],
    )
    prompt_compile.add_argument(
        "--mode",
        default="flash_sheet",
        choices=["flash_sheet", "on_skin"],
    )
    prompt_compile.add_argument("--subject-ref", action="append")
    prompt_compile.add_argument("--style-ref", action="append")
    prompt_compile.add_argument("--json", action="store_true")

    daily_p = sub.add_parser("daily", help="Run an idempotent daily batch and build galleries.")
    daily_p.add_argument("--date", help="Run date in YYYY-MM-DD (defaults to today).")
    daily_p.add_argument("--count", type=int, default=4)
    daily_p.add_argument(
        "--provider",
        default="stub",
        choices=["stub", "gemini", "fal", "bfl"],
    )
    daily_p.add_argument(
        "--mode",
        default="flash_sheet",
        choices=["flash_sheet", "on_skin"],
    )
    daily_p.add_argument("--resolution", default="1K", choices=["1K", "2K", "4K"])
    daily_p.add_argument("--runs-dir", default="runs")
    daily_p.add_argument("--force", action="store_true")

    gal_p = sub.add_parser("gallery", help="Rebuild static HTML galleries from manifests.")
    gal_sub = gal_p.add_subparsers(dest="gallery_cmd", required=True)
    gal_build = gal_sub.add_parser("build", help="Build daily and index HTML galleries.")
    gal_build.add_argument("--runs-dir", default="runs")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "providers":
            return _cmd_providers()
        if args.command == "catalog" and args.catalog_cmd == "list":
            return _cmd_catalog_list(args.universes, args.artists, args.category)
        if args.command == "pinterest" and args.pinterest_cmd == "fetch":
            return _cmd_pinterest_fetch(args)
        if args.command == "prompt" and args.prompt_cmd == "compile":
            return _cmd_prompt_compile(args)
        if args.command == "daily":
            return _cmd_daily(args)
        if args.command == "gallery" and args.gallery_cmd == "build":
            return _cmd_gallery_build(args)
    except (
        CatalogError,
        PinterestConfigError,
        PinterestRequestError,
        ProviderConfigError,
        ProviderRequestError,
        ValueError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
