"""Tests for deterministic daily planning and idempotent batch execution."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from geek_ink.catalog import CatalogError, load_catalog
from geek_ink.domain import GenerationRequest, GenerationResult
from geek_ink.pipeline import plan_daily_briefs, run_daily_batch
from geek_ink.providers import ProviderRequestError, StubImageProvider
from tests.fixture_catalog import load_fixture_catalog


class _CountingProvider:
    name = "counting"
    default_model = "counter-v1"

    def __init__(self, fail_on_call: int | None = None) -> None:
        self.calls = 0
        self.fail_on_call = fail_on_call
        self._stub = StubImageProvider()

    def estimated_cost_usd(self, resolution: str) -> float:
        return 0.04

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.calls += 1
        if self.fail_on_call == self.calls:
            raise ProviderRequestError("simulated upstream failure")
        res = self._stub.generate(request)
        return res.model_copy(
            update={
                "provider": self.name,
                "model": self.default_model,
                "estimated_cost_usd": 0.04,
            }
        )


def test_plan_daily_briefs_maximizes_universe_and_artist_diversity() -> None:
    catalog = load_fixture_catalog()
    run_date = date(2026, 12, 28)
    first = plan_daily_briefs(run_date, count=4, catalog=catalog)
    second = plan_daily_briefs(run_date, count=4, catalog=catalog)

    assert [b.brief_id for b in first] == [b.brief_id for b in second]
    assert len({b.universe.id for b in first}) == 4
    assert len({b.artist.id for b in first}) == 4


def test_plan_daily_briefs_rejects_empty_artist_catalog() -> None:
    with pytest.raises(CatalogError, match="no artist profiles"):
        plan_daily_briefs(date(2026, 12, 28), count=2, catalog=load_catalog())


def test_run_daily_batch_is_idempotent_and_force_regenerates(tmp_path: Path) -> None:
    catalog = load_fixture_catalog()
    run_date = date(2026, 12, 28)
    runs_dir = tmp_path / "runs"

    provider1 = _CountingProvider()
    manifest1 = run_daily_batch(
        run_date=run_date,
        count=3,
        provider=provider1,
        catalog=catalog,
        runs_dir=runs_dir,
    )
    assert provider1.calls == 3
    assert all(item.status == "completed" and not item.reused for item in manifest1.items)
    assert manifest1.total_estimated_cost_usd == 0.12

    for item in manifest1.items:
        assert item.whisk_file is not None
        whisk = json.loads(Path(item.whisk_file).read_text(encoding="utf-8"))
        assert whisk["subject"]
        assert whisk["scene"]
        assert whisk["style"]

    assert (runs_dir / "2026-12-28" / "gallery.html").is_file()
    assert (runs_dir / "index.html").is_file()

    # Second run reuses all existing completed items without invoking provider.
    provider2 = _CountingProvider()
    manifest2 = run_daily_batch(
        run_date=run_date,
        count=3,
        provider=provider2,
        catalog=catalog,
        runs_dir=runs_dir,
    )
    assert provider2.calls == 0
    assert all(item.status == "skipped" and item.reused for item in manifest2.items)
    assert manifest2.total_estimated_cost_usd == 0.0

    # Force run regenerates all items.
    provider3 = _CountingProvider()
    manifest3 = run_daily_batch(
        run_date=run_date,
        count=3,
        provider=provider3,
        catalog=catalog,
        runs_dir=runs_dir,
        force=True,
    )
    assert provider3.calls == 3
    assert all(item.status == "completed" and not item.reused for item in manifest3.items)


def test_run_daily_batch_isolates_item_failure(tmp_path: Path) -> None:
    catalog = load_fixture_catalog()
    provider = _CountingProvider(fail_on_call=2)
    manifest = run_daily_batch(
        run_date=date(2026, 12, 29),
        count=3,
        provider=provider,
        catalog=catalog,
        runs_dir=tmp_path / "runs",
    )
    statuses = [item.status for item in manifest.items]
    assert statuses == ["completed", "failed", "completed"]
    assert manifest.items[1].error is not None
    assert "simulated upstream failure" in manifest.items[1].error
