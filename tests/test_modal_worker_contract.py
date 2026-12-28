"""Pure CPU contract tests for deploy/modal_tattoo_worker.py."""

from __future__ import annotations

import base64
import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

WORKER_PATH = Path(__file__).resolve().parent.parent / "deploy" / "modal_tattoo_worker.py"


def _load_worker_module() -> ModuleType:
    module_name = "modal_tattoo_worker_contract_under_test"
    spec = importlib.util.spec_from_file_location(module_name, WORKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


worker = _load_worker_module()


def _make_contrast_png_bytes(size: tuple[int, int] = (256, 256)) -> bytes:
    img = Image.new("RGB", size, (0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad_x = size[0] // 4
    pad_y = size[1] // 4
    draw.rectangle((pad_x, pad_y, size[0] - pad_x, size[1] - pad_y), fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_model_constants() -> None:
    assert worker.DEFAULT_BASE_MODEL == "stabilityai/stable-diffusion-xl-base-1.0"
    assert worker.CONTROLNET_MODEL_ID == "diffusers/controlnet-canny-sdxl-1.0"
    assert worker.IP_ADAPTER_REPO == "h94/IP-Adapter"


def test_build_instantstyle_scale_exact_structure() -> None:
    assert worker.build_instantstyle_scale(0.85) == {"up": {"block_0": [0.0, 0.85, 0.0]}}
    assert worker.build_instantstyle_scale(1) == {"up": {"block_0": [0.0, 1.0, 0.0]}}


@pytest.mark.parametrize(
    ("header", "expected_secret", "is_valid"),
    [
        ("Bearer top-secret", "top-secret", True),
        ("bearer top-secret", "top-secret", True),
        (None, "top-secret", False),
        ("", "top-secret", False),
        ("Basic top-secret", "top-secret", False),
        ("Bearer ", "top-secret", False),
        ("Bearer wrong-secret", "top-secret", False),
        ("Bearer top-secret", "", False),
        ("", "", False),
    ],
)
def test_verify_bearer_token(
    header: str | None,
    expected_secret: str,
    is_valid: bool,
) -> None:
    assert worker.verify_bearer_token(header, expected_secret) is is_valid


def test_extract_canny_edges_rgb_returns_exact_size_rgb_png() -> None:
    src_bytes = _make_contrast_png_bytes((200, 160))
    out_bytes = worker.extract_canny_edges_rgb(src_bytes, width=128, height=192)

    with Image.open(io.BytesIO(out_bytes)) as result:
        assert result.format == "PNG"
        assert result.mode == "RGB"
        assert result.size == (128, 192)
        pixels = result.tobytes()
        assert min(pixels) == 0 and max(pixels) > 0


def test_decode_b64_image_plain_and_data_uri() -> None:
    raw = _make_contrast_png_bytes((64, 64))
    encoded = base64.b64encode(raw).decode("ascii")

    assert worker.decode_b64_image(encoded) == raw
    assert worker.decode_b64_image(f"data:image/png;base64,{encoded}") == raw
    assert worker.decode_b64_image(f"{encoded[:20]}\n{encoded[20:]}") == raw


@pytest.mark.parametrize(
    "bad_input",
    [
        "",
        "data:image/png,not-base64",
        "not!valid!base64",
    ],
)
def test_decode_b64_image_rejects_invalid_input(bad_input: str) -> None:
    with pytest.raises(ValueError):
        worker.decode_b64_image(bad_input)


def test_generate_request_payload_defaults_and_bounds() -> None:
    req = worker.GenerateRequestPayload(prompt="blackwork raven skull tattoo flash")
    assert req.negative_prompt == ""
    assert req.subject_image_b64 is None
    assert req.style_images_b64 == []
    assert req.width == 896
    assert req.height == 1152
    assert req.steps == 30
    assert req.guidance_scale == 7.0
    assert req.controlnet_scale == 0.55
    assert req.style_scale == 0.85
    assert req.seed is None

    min_req = worker.GenerateRequestPayload(
        prompt="minimal sigil",
        width=256,
        height=256,
        steps=1,
        guidance_scale=0.0,
        controlnet_scale=0.0,
        style_scale=0.0,
        seed=0,
    )
    assert min_req.width == 256
    assert min_req.seed == 0

    max_req = worker.GenerateRequestPayload(
        prompt="full backpiece",
        width=2048,
        height=2048,
        steps=100,
        guidance_scale=20.0,
        controlnet_scale=2.0,
        style_scale=2.0,
    )
    assert max_req.height == 2048

    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload()
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad width", width=255)
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad height", height=2049)
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad steps", steps=0)
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad steps", steps=101)
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad cfg", guidance_scale=20.1)
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad controlnet", controlnet_scale=2.1)
    with pytest.raises(ValidationError):
        worker.GenerateRequestPayload(prompt="bad style", style_scale=-0.1)


def test_generate_response_payload_defaults_and_validation() -> None:
    resp = worker.GenerateResponsePayload(
        image_b64="abc123",
        seed=42,
        elapsed_seconds=3.21,
        base_model=worker.DEFAULT_BASE_MODEL,
    )
    assert resp.mime_type == "image/png"
    assert resp.gpu == "L40S"
    assert resp.seed == 42
    assert resp.elapsed_seconds == 3.21

    with pytest.raises(ValidationError):
        worker.GenerateResponsePayload(image_b64="abc123")
