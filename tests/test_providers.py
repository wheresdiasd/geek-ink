"""Tests for image provider adapters, retries, and offline stub rendering."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from geek_ink.domain import GenerationRequest, ReferenceImage, TattooBrief
from geek_ink.prompt_engine import compile_prompt
from geek_ink.providers import (
    BflImageProvider,
    FalImageProvider,
    GeminiImageProvider,
    ProviderConfigError,
    ProviderRequestError,
    StubImageProvider,
    get_provider,
)
from tests.fixture_catalog import load_fixture_catalog


def _png_bytes(color: tuple[int, int, int] = (10, 90, 140)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_request(tmp_path: Path) -> GenerationRequest:
    subj_file = tmp_path / "subj.png"
    style_file = tmp_path / "style.png"
    subj_file.write_bytes(_png_bytes((200, 30, 30)))
    style_file.write_bytes(_png_bytes((30, 200, 30)))

    catalog = load_fixture_catalog()
    universe = catalog.get_universe("star_wars")
    character = catalog.get_character("darth_vader")
    artist = catalog.get_artist("fixture_dark_noir")
    brief = TattooBrief(
        brief_id="2026-12-28-darth_vader-fixture_dark_noir",
        date="2026-12-28",
        character=character,
        universe=universe,
        artist=artist,
        placement="upper_arm_sleeve",
        output_mode="on_skin",
        subject_refs=[
            ReferenceImage(
                role="subject",
                source="rss",
                label="Vader helmet ref",
                local_path=str(subj_file),
            )
        ],
        style_refs=[
            ReferenceImage(
                role="style",
                source="local",
                label="Dark noir black and grey ref",
                local_path=str(style_file),
            )
        ],
    )
    compiled = compile_prompt(brief)
    return GenerationRequest(brief=brief, compiled=compiled, resolution="2K", aspect_ratio="3:4")


def test_stub_provider_renders_valid_1024_png(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    result = StubImageProvider().generate(request)

    assert result.provider == "stub"
    assert result.estimated_cost_usd == 0.0
    assert result.mime_type == "image/png"
    with Image.open(io.BytesIO(result.image_bytes)) as img:
        assert img.size == (1024, 1024)
        assert img.format == "PNG"


def test_providers_raise_config_error_when_keys_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    request = _make_request(tmp_path)
    for var in ("GEMINI_API_KEY", "FAL_KEY", "BFL_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ProviderConfigError):
        get_provider("gemini").generate(request)
    with pytest.raises(ProviderConfigError):
        get_provider("fal").generate(request)
    with pytest.raises(ProviderConfigError):
        get_provider("bfl").generate(request)


def test_gemini_provider_sends_labeled_parts_and_retries_429(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    out_bytes = _png_bytes((90, 90, 220))
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert req.headers["x-goog-api-key"] == "gem-secret"
        payload = json.loads(req.content.decode("utf-8"))
        parts = payload["contents"][0]["parts"]
        assert "[IMAGE 1: SUBJECT_REFERENCE]" in parts[0]["text"]
        assert "inlineData" in parts[1]
        assert "[IMAGE 2: STYLE_REFERENCE]" in parts[2]["text"]
        assert "inlineData" in parts[3]
        assert payload["generationConfig"]["imageConfig"]["imageSize"] == "2K"

        if calls == 1:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "inlineData": {
                                        "mimeType": "image/png",
                                        "data": base64.b64encode(out_bytes).decode("ascii"),
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = GeminiImageProvider(api_key="gem-secret", client=client, sleep_fn=lambda _: None)
    result = provider.generate(request)

    assert calls == 2
    assert result.image_bytes == out_bytes
    assert result.estimated_cost_usd == 0.0504


def test_fal_provider_sends_data_uris_and_retries_500(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    out_bytes = _png_bytes((10, 200, 120))
    post_calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal post_calls
        if req.method == "POST":
            post_calls += 1
            assert req.headers["Authorization"] == "Key fal-secret"
            payload = json.loads(req.content.decode("utf-8"))
            assert len(payload["image_urls"]) == 2
            assert payload["image_urls"][0].startswith("data:image/png;base64,")
            if post_calls == 1:
                return httpx.Response(500, text="server error")
            return httpx.Response(
                200,
                json={"images": [{"url": "https://cdn.fal.test/out.png"}]},
            )
        return httpx.Response(200, content=out_bytes, headers={"content-type": "image/png"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = FalImageProvider(api_key="fal-secret", client=client, sleep_fn=lambda _: None)
    result = provider.generate(request)

    assert post_calls == 2
    assert result.image_bytes == out_bytes
    assert result.estimated_cost_usd == 0.06


def test_bfl_provider_submits_polls_and_downloads(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    out_bytes = _png_bytes((220, 180, 40))
    polls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal polls
        if req.method == "POST":
            assert req.headers["x-key"] == "bfl-secret"
            payload = json.loads(req.content.decode("utf-8"))
            assert "input_image" in payload
            assert "input_image_2" in payload
            return httpx.Response(
                200,
                json={"id": "job1", "polling_url": "https://api.bfl.ai/v1/get_result?id=job1"},
            )
        if "get_result" in str(req.url):
            polls += 1
            if polls == 1:
                return httpx.Response(200, json={"status": "Pending"})
            return httpx.Response(
                200,
                json={"status": "Ready", "result": {"sample": "https://cdn.bfl.test/res.png"}},
            )
        return httpx.Response(200, content=out_bytes, headers={"content-type": "image/png"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = BflImageProvider(
        api_key="bfl-secret",
        client=client,
        sleep_fn=lambda _: None,
        max_poll_attempts=5,
    )
    result = provider.generate(request)

    assert polls == 2
    assert result.image_bytes == out_bytes
    assert result.estimated_cost_usd == 0.05


def test_gemini_raises_request_error_on_missing_inline_image(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": "only text"}]}}]}
            )
        )
    )
    provider = GeminiImageProvider(api_key="gem-secret", client=client, sleep_fn=lambda _: None)
    with pytest.raises(ProviderRequestError, match="inline image data"):
        provider.generate(request)
