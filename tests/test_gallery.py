"""Tests for static HTML gallery escaping and index sorting."""

from __future__ import annotations

import json
from pathlib import Path

from geek_ink.domain import RunItemRecord, RunManifest
from geek_ink.gallery import build_index_gallery, build_run_gallery


def test_build_run_gallery_escapes_untrusted_html(tmp_path: Path) -> None:
    run_dir = tmp_path / "2026-12-28"
    brief_id = "2026-12-28-xss-test"
    item_dir = run_dir / "items" / brief_id
    item_dir.mkdir(parents=True)

    (item_dir / "prompt.txt").write_text("<script>alert('prompt')</script>", encoding="utf-8")
    (item_dir / "whisk_pack.json").write_text(
        json.dumps(
            {
                "subject": "<img src=x onerror=alert(1)>",
                "scene": "scene",
                "style": "style",
            }
        ),
        encoding="utf-8",
    )
    (item_dir / "metadata.json").write_text(
        json.dumps(
            {
                "character_name": "<b>BadChar</b>",
                "universe_name": "BadUniverse",
                "artist_name": "BadArtist",
                "artist_handle": "@bad",
                "style_dna": {"substyle": "<script>dna()</script>"},
                "lint_issues": [
                    {
                        "code": "bad",
                        "severity": "error",
                        "message": "<script>lint()</script>",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    manifest = RunManifest(
        date="2026-12-28",
        provider="stub",
        count_requested=1,
        total_estimated_cost_usd=0.0,
        items=[
            RunItemRecord(
                brief_id=brief_id,
                character_id="xss",
                universe_id="test",
                artist_id="artist",
                placement="forearm",
                output_mode="flash_sheet",
                status="failed",
                provider="stub",
                model="test",
                estimated_cost_usd=0.0,
                error="<script>err()</script>",
            )
        ],
    )

    gallery_path = build_run_gallery(run_dir, manifest=manifest)
    html_text = gallery_path.read_text(encoding="utf-8")

    assert "<script>alert('prompt')</script>" not in html_text
    assert "<script>dna()</script>" not in html_text
    assert "<script>lint()</script>" not in html_text
    assert "<script>err()</script>" not in html_text
    assert "&lt;script&gt;alert(&#x27;prompt&#x27;)&lt;/script&gt;" in html_text
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_text


def test_build_index_gallery_sorts_newest_first(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    for day in ("2026-12-20", "2026-12-28", "2026-12-24"):
        d = runs_dir / day
        d.mkdir(parents=True)
        manifest = RunManifest(
            date=day,
            provider="stub",
            count_requested=4,
            total_estimated_cost_usd=0.0,
            items=[],
        )
        (d / "manifest.json").write_text(manifest.model_dump_json(), encoding="utf-8")

    index_path = build_index_gallery(runs_dir)
    content = index_path.read_text(encoding="utf-8")
    assert content.index("2026-12-28") < content.index("2026-12-24") < content.index("2026-12-20")
