"""Tests for ModalImageProvider, retries, CLI wiring, and end-to-end execution."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from PIL import Image

from geek_ink.cli import main
from geek_ink.domain import (
    CharacterCandidateImage,
    GenerationRequest,
    ReferenceImage,
    TattooBrief,
)
from geek_ink.prompt_engine import compile_prompt
from geek_ink.providers import (
    MODAL_COSTS,
    ModalImageProvider,
    ProviderConfigError,
    ProviderRequestError,
    get_provider,
)
from tests.fixture_catalog import load_fixture_catalog, write_fixture_catalog_dir

ENDPOINT_URL = "https://modal.test/generate"
API_KEY = "modal-secret-token"


def _png_bytes(color: tuple[int, int, int] = (20, 120, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_request(
    tmp_path: Path,
    *,
    aspect_ratio: str = "3:4",
    resolution: str = "1K",
    subject_refs: list[ReferenceImage] | None = None,
    style_refs: list[ReferenceImage] | None = None,
) -> GenerationRequest:
    if subject_refs is None:
        subj_file = tmp_path / "subj_0.png"
        subj_file.write_bytes(_png_bytes((200, 30, 30)))
        subject_refs = [
            ReferenceImage(
                role="subject",
                source="local",
                label="Vader helmet ref",
                local_path=str(subj_file),
            )
        ]
    if style_refs is None:
        style_file = tmp_path / "style_0.png"
        style_file.write_bytes(_png_bytes((30, 200, 30)))
        style_refs = [
            ReferenceImage(
                role="style",
                source="local",
                label="Jarlier ref",
                local_path=str(style_file),
            )
        ]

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
        output_mode="flash_sheet",
        subject_refs=subject_refs,
        style_refs=style_refs,
    )
    compiled = compile_prompt(brief)
    return GenerationRequest(
        brief=brief,
        compiled=compiled,
        resolution=resolution,
        aspect_ratio=aspect_ratio,
    )


def _clear_modal_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "MODAL_ENDPOINT_URL",
        "GEEK_INK_MODAL_API_KEY",
        "GEEK_INK_MODAL_STYLE_SCALE",
        "GEEK_INK_MODAL_CONTROLNET_SCALE",
        "GEEK_INK_MODAL_STEPS",
    ):
        monkeypatch.delenv(var, raising=False)


def test_modal_missing_or_blank_credentials_raise_config_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    request = _make_request(tmp_path)
    _clear_modal_env(monkeypatch)

    with pytest.raises(ProviderConfigError, match="MODAL_ENDPOINT_URL"):
        get_provider("modal").generate(request)

    monkeypatch.setenv("MODAL_ENDPOINT_URL", ENDPOINT_URL)
    with pytest.raises(ProviderConfigError, match="GEEK_INK_MODAL_API_KEY"):
        get_provider("modal").generate(request)

    monkeypatch.setenv("MODAL_ENDPOINT_URL", "   ")
    monkeypatch.setenv("GEEK_INK_MODAL_API_KEY", API_KEY)
    with pytest.raises(ProviderConfigError, match="MODAL_ENDPOINT_URL"):
        get_provider("modal").generate(request)

    monkeypatch.setenv("MODAL_ENDPOINT_URL", ENDPOINT_URL)
    monkeypatch.setenv("GEEK_INK_MODAL_API_KEY", "   ")
    with pytest.raises(ProviderConfigError, match="GEEK_INK_MODAL_API_KEY"):
        get_provider("modal").generate(request)


def test_modal_invalid_numeric_env_raises_config_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_modal_env(monkeypatch)
    monkeypatch.setenv("MODAL_ENDPOINT_URL", ENDPOINT_URL)
    monkeypatch.setenv("GEEK_INK_MODAL_API_KEY", API_KEY)

    monkeypatch.setenv("GEEK_INK_MODAL_STYLE_SCALE", "not-a-float")
    with pytest.raises(ProviderConfigError, match="GEEK_INK_MODAL_STYLE_SCALE"):
        get_provider("modal")

    monkeypatch.delenv("GEEK_INK_MODAL_STYLE_SCALE")
    monkeypatch.setenv("GEEK_INK_MODAL_STEPS", "thirty")
    with pytest.raises(ProviderConfigError, match="GEEK_INK_MODAL_STEPS"):
        get_provider("modal")


def test_modal_payload_refs_and_metadata_parsing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _clear_modal_env(monkeypatch)
    monkeypatch.setenv("MODAL_ENDPOINT_URL", ENDPOINT_URL)
    monkeypatch.setenv("GEEK_INK_MODAL_API_KEY", API_KEY)
    monkeypatch.setenv("GEEK_INK_MODAL_STYLE_SCALE", "0.72")
    monkeypatch.setenv("GEEK_INK_MODAL_CONTROLNET_SCALE", "0.40")
    monkeypatch.setenv("GEEK_INK_MODAL_STEPS", "24")

    subj_bytes = _png_bytes((210, 10, 10))
    subj_path = tmp_path / "subj_valid.png"
    subj_path.write_bytes(subj_bytes)
    subj_extra = tmp_path / "subj_second.png"
    subj_extra.write_bytes(_png_bytes((150, 10, 10)))

    style_bytes_list: list[bytes] = []
    style_refs: list[ReferenceImage] = [
        ReferenceImage(
            role="style",
            source="url",
            label="remote only style",
            local_path=None,
            source_url="https://example.test/style.png",
        )
    ]
    for idx in range(4):
        raw = _png_bytes((10, 40 * idx + 20, 200))
        path = tmp_path / f"style_{idx}.png"
        path.write_bytes(raw)
        style_bytes_list.append(raw)
        style_refs.append(
            ReferenceImage(
                role="style",
                source="local",
                label=f"style {idx}",
                local_path=str(path),
            )
        )

    subject_refs = [
        ReferenceImage(
            role="subject",
            source="local",
            label="missing subject",
            local_path=str(tmp_path / "does_not_exist.png"),
        ),
        ReferenceImage(
            role="subject",
            source="local",
            label="valid subject",
            local_path=str(subj_path),
        ),
        ReferenceImage(
            role="subject",
            source="local",
            label="second subject",
            local_path=str(subj_extra),
        ),
    ]
    request = _make_request(tmp_path, subject_refs=subject_refs, style_refs=style_refs)
    out_bytes = _png_bytes((80, 90, 230))
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["method"] = req.method
        captured["url"] = str(req.url)
        captured["auth"] = req.headers.get("Authorization")
        captured["body"] = json.loads(req.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "image_b64": base64.b64encode(out_bytes).decode("ascii"),
                "mime_type": "image/png",
                "seed": 0,
                "elapsed_seconds": 3.45,
                "base_model": "OnomaAIResearch/Illustrious-xl-early-release-v0",
                "gpu": "L40S",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = get_provider("modal", client=client, sleep_fn=lambda _: None)
    result = provider.generate(request)

    assert captured["method"] == "POST"
    assert captured["url"] == ENDPOINT_URL
    assert captured["auth"] == f"Bearer {API_KEY}"

    body = captured["body"]
    assert body["prompt"] == request.compiled.universal_prompt
    assert body["negative_prompt"] == ", ".join(request.compiled.negative_constraints)
    assert body["subject_image_b64"] == base64.b64encode(subj_bytes).decode("ascii")
    assert body["style_images_b64"] == [
        base64.b64encode(raw).decode("ascii") for raw in style_bytes_list[:3]
    ]
    assert body["width"] == 896
    assert body["height"] == 1152
    assert body["steps"] == 24
    assert body["guidance_scale"] == 7.0
    assert body["controlnet_scale"] == 0.40
    assert body["style_scale"] == 0.72

    assert result.provider == "modal"
    assert result.model == "OnomaAIResearch/Illustrious-xl-early-release-v0"
    assert result.image_bytes == out_bytes
    assert result.mime_type == "image/png"
    assert result.estimated_cost_usd == MODAL_COSTS["1K"]
    assert result.metadata["seed"] == "0"
    assert result.metadata["elapsed_seconds"] == "3.45"
    assert result.metadata["gpu"] == "L40S"


@pytest.mark.parametrize(
    ("aspect_ratio", "resolution", "expected_w", "expected_h"),
    [
        ("3:4", "1K", 896, 1152),
        ("1:1", "1K", 1024, 1024),
        ("9:16", "1K", 768, 1344),
        ("16:9", "1K", 896, 1152),
        ("3:4", "2K", 1088, 1408),
        ("1:1", "2K", 1280, 1280),
        ("9:16", "2K", 768, 1344),
    ],
)
def test_modal_aspect_ratio_and_resolution_dimensions(
    tmp_path: Path,
    aspect_ratio: str,
    resolution: str,
    expected_w: int,
    expected_h: int,
) -> None:
    request = _make_request(
        tmp_path,
        aspect_ratio=aspect_ratio,
        resolution=resolution,
        subject_refs=[],
        style_refs=[],
    )
    out_bytes = _png_bytes()
    captured_body: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured_body.update(json.loads(req.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "image_b64": base64.b64encode(out_bytes).decode("ascii"),
                "mime_type": "image/png",
                "seed": 42,
                "elapsed_seconds": 1.2,
                "base_model": ModalImageProvider.default_model,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ModalImageProvider(
        endpoint_url=ENDPOINT_URL,
        api_key=API_KEY,
        client=client,
        sleep_fn=lambda _: None,
    )
    result = provider.generate(request)

    assert captured_body["subject_image_b64"] is None
    assert captured_body["style_images_b64"] == []
    assert captured_body["width"] == expected_w
    assert captured_body["height"] == expected_h
    assert expected_w <= 1536 and expected_h <= 1536
    assert expected_w % 64 == 0 and expected_h % 64 == 0
    assert captured_body["steps"] == 30
    assert captured_body["style_scale"] == 0.85
    assert captured_body["controlnet_scale"] == 0.55
    assert result.estimated_cost_usd == MODAL_COSTS[resolution]


@pytest.mark.parametrize("status_code", [401, 403, 422])
def test_modal_non_retryable_client_errors_fail_immediately(
    tmp_path: Path,
    status_code: int,
) -> None:
    request = _make_request(tmp_path)
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, text=f"http {status_code}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ModalImageProvider(
        endpoint_url=ENDPOINT_URL,
        api_key=API_KEY,
        client=client,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ProviderRequestError, match=f"HTTP {status_code}"):
        provider.generate(request)

    assert calls == 1


def test_modal_retries_503_and_succeeds(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    out_bytes = _png_bytes((240, 200, 30))
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="warming GPU")
        return httpx.Response(
            200,
            json={
                "image_b64": base64.b64encode(out_bytes).decode("ascii"),
                "mime_type": "image/png",
                "seed": 7,
                "elapsed_seconds": 4.1,
                "base_model": ModalImageProvider.default_model,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = ModalImageProvider(
        endpoint_url=ENDPOINT_URL,
        api_key=API_KEY,
        client=client,
        sleep_fn=lambda _: None,
    )
    result = provider.generate(request)

    assert calls == 2
    assert result.image_bytes == out_bytes


def test_modal_invalid_response_payload_raises_request_error(tmp_path: Path) -> None:
    request = _make_request(tmp_path)
    client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"seed": 1}))
    )
    provider = ModalImageProvider(
        endpoint_url=ENDPOINT_URL,
        api_key=API_KEY,
        client=client,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(ProviderRequestError, match="image_b64"):
        provider.generate(request)


def test_cli_execute_generator_modal_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("MODAL_ENDPOINT_URL", ENDPOINT_URL)
    monkeypatch.setenv("GEEK_INK_MODAL_API_KEY", API_KEY)

    cand_dir = tmp_path / "candidates"
    cand_dir.mkdir()
    img_path = cand_dir / "spidey.png"
    img_path.write_bytes(_png_bytes((220, 20, 20)))
    candidate = CharacterCandidateImage(
        image_id="spidey_1",
        character_id="spider_man",
        image_path=str(img_path),
        source="local",
        pose_tag="crouched",
        angle_tag="low_angle",
        expression_tag="intense",
        composition_type="dynamic_action",
        caption="Spider-Man crouched comic ink",
    )
    manifest_path = cand_dir / "candidates.json"
    manifest_path.write_text(
        json.dumps({"candidates": [candidate.model_dump()]}),
        encoding="utf-8",
    )

    out_bytes = _png_bytes((40, 140, 220))
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        assert req.headers["Authorization"] == f"Bearer {API_KEY}"
        return httpx.Response(
            200,
            json={
                "image_b64": base64.b64encode(out_bytes).decode("ascii"),
                "mime_type": "image/png",
                "seed": 99,
                "elapsed_seconds": 2.3,
                "base_model": "stabilityai/stable-diffusion-xl-base-1.0",
                "gpu": "L40S",
            },
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def mock_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    out_dir = tmp_path / "modal_exec_out"
    cat_dir = write_fixture_catalog_dir(tmp_path / "fixture_cat")
    with patch("geek_ink.providers.httpx.Client", side_effect=mock_client):
        code = main(
            [
                "execute",
                "--idea",
                "Gritty comic ink Spider-Man halftone crimson",
                "--artist",
                "fixture_comic_grit",
                "--catalog-dir",
                str(cat_dir),
                "--candidates-manifest",
                str(manifest_path),
                "--generator",
                "modal",
                "--output-dir",
                str(out_dir),
            ]
        )

    assert code == 0
    assert seen == [ENDPOINT_URL]
    assert (out_dir / "output.png").read_bytes() == out_bytes
    assert (out_dir / "report.html").is_file()
    stdout = capsys.readouterr().out
    assert "Stage 5 (Generate):  modal (stabilityai/stable-diffusion-xl-base-1.0)" in stdout


def test_cli_providers_includes_modal(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["providers"]) == 0
    out = capsys.readouterr().out
    assert "modal" in out
    assert "MODAL_ENDPOINT_URL" in out
    assert "$0.0025" in out
