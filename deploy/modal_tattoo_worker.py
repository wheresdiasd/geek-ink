"""Modal serverless GPU worker for SDXL / Illustrious XL + IP-Adapter + ControlNet Canny.

Pure helpers and Pydantic request/response models stay importable on CPU without
``modal``, ``torch``, or ``cv2`` installed so contract tests run locally.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import io
import os
import secrets
import time
from typing import Any

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, ValidationError

try:
    import modal
except ImportError:
    modal = None

DEFAULT_BASE_MODEL = "stabilityai/stable-diffusion-xl-base-1.0"
CONTROLNET_MODEL_ID = "diffusers/controlnet-canny-sdxl-1.0"
IP_ADAPTER_REPO = "h94/IP-Adapter"
IP_ADAPTER_SUBFOLDER = "sdxl_models"
IP_ADAPTER_WEIGHT_NAME = "ip-adapter_sdxl_vit-h.bin"
IP_ADAPTER_IMAGE_ENCODER_SUBFOLDER = "models/image_encoder"
MAX_STYLE_IMAGES = 3


class GenerateRequestPayload(BaseModel):
    """JSON request contract for the tattoo worker endpoint."""

    prompt: str
    negative_prompt: str = ""
    subject_image_b64: str | None = None
    style_images_b64: list[str] = Field(default_factory=list)
    width: int = Field(default=896, ge=256, le=2048)
    height: int = Field(default=1152, ge=256, le=2048)
    steps: int = Field(default=30, ge=1, le=100)
    guidance_scale: float = Field(default=7.0, ge=0.0, le=20.0)
    controlnet_scale: float = Field(default=0.55, ge=0.0, le=2.0)
    style_scale: float = Field(default=0.85, ge=0.0, le=2.0)
    seed: int | None = None


class GenerateResponsePayload(BaseModel):
    """JSON response contract returned by the tattoo worker endpoint."""

    image_b64: str
    mime_type: str = "image/png"
    seed: int
    elapsed_seconds: float
    base_model: str
    gpu: str = "L40S"


def build_instantstyle_scale(style_scale: float) -> dict[str, dict[str, list[float]]]:
    """Build InstantStyle style-only UNet block scale mapping for SDXL.

    Restricts IP-Adapter injection to ``up.block_0`` layer 1 so reference style
    transfers without leaking the source image's subject or composition.
    """
    return {"up": {"block_0": [0.0, float(style_scale), 0.0]}}


def verify_bearer_token(authorization_header: str | None, expected_secret: str) -> bool:
    """Validate an HTTP ``Authorization: Bearer <token>`` header in constant time."""
    if not expected_secret or not authorization_header:
        return False
    parts = authorization_header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    token = parts[1].strip()
    if not token:
        return False
    return hmac.compare_digest(token, expected_secret)


def decode_b64_image(raw_b64: str) -> bytes:
    """Decode plain base64 or a ``data:image/...;base64,...`` URI into raw bytes."""
    candidate = raw_b64.strip()
    if not candidate:
        raise ValueError("Image payload is empty.")
    if candidate.startswith("data:"):
        header, sep, data = candidate.partition(",")
        if not sep or ";base64" not in header.lower():
            raise ValueError("Data URI must use base64 encoding.")
        candidate = data
    compact = "".join(candidate.split())
    try:
        return base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 image data.") from exc


def extract_canny_edges_rgb(
    image_bytes: bytes,
    width: int,
    height: int,
    low: int = 100,
    high: int = 200,
) -> bytes:
    """Resize an image and return an RGB PNG edge map for ControlNet Canny.

    Uses ``cv2.Canny`` when OpenCV and NumPy are available; falls back to Pillow
    grayscale edge detection for deterministic CPU-only execution and tests.
    """
    with Image.open(io.BytesIO(image_bytes)) as src:
        resized = src.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)

    try:
        import cv2
        import numpy as np
    except ImportError:
        edge_image = ImageOps.grayscale(resized).filter(ImageFilter.FIND_EDGES).convert("RGB")
    else:
        gray = cv2.cvtColor(np.asarray(resized), cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(gray, low, high)
        edge_image = Image.fromarray(edges, mode="L").convert("RGB")

    output = io.BytesIO()
    edge_image.save(output, format="PNG")
    return output.getvalue()


if modal is not None:
    try:
        from fastapi import Request
        from fastapi.responses import JSONResponse
    except ImportError:
        Request = Any  # type: ignore[assignment,misc]
        JSONResponse = Any  # type: ignore[assignment,misc]

    app = modal.App("geek-ink-sdxl-ipadapter")
    weights_vol = modal.Volume.from_name("geek-ink-weights", create_if_missing=True)
    worker_image = (
        modal.Image.debian_slim(python_version="3.11")
        .apt_install("libgl1", "libglib2.0-0")
        .pip_install(
            "torch>=2.4,<2.7",
            "torchvision>=0.19,<0.22",
            "diffusers>=0.32,<0.35",
            "transformers>=4.46,<4.52",
            "accelerate>=1.0",
            "safetensors>=0.4",
            "peft>=0.13",
            "opencv-python-headless>=4.10",
            "pillow>=10.4",
            "hf-transfer>=0.1.8",
            "fastapi[standard]>=0.115",
            "pydantic>=2.7",
        )
        .env({"HF_HUB_CACHE": "/cache", "HF_HUB_ENABLE_HF_TRANSFER": "1"})
    )

    @app.cls(
        image=worker_image,
        gpu="L40S",
        volumes={"/cache": weights_vol},
        secrets=[modal.Secret.from_name("geek-ink-api-auth")],
        scaledown_window=60,
        timeout=600,
    )
    class TattooWorker:
        """GPU worker serving InstantStyle SDXL/Illustrious generation over HTTP."""

        @modal.enter()
        def load_pipeline(self) -> None:
            import torch
            from diffusers import ControlNetModel, StableDiffusionXLControlNetPipeline
            from transformers import CLIPVisionModelWithProjection

            self.base_model = os.environ.get("GEEK_INK_BASE_MODEL", DEFAULT_BASE_MODEL)
            controlnet = ControlNetModel.from_pretrained(
                CONTROLNET_MODEL_ID,
                torch_dtype=torch.float16,
            )
            # ip-adapter_sdxl_vit-h.bin expects OpenCLIP ViT-H/14 embeddings rather
            # than SDXL's default ViT-bigG encoder in sdxl_models/image_encoder.
            image_encoder = CLIPVisionModelWithProjection.from_pretrained(
                IP_ADAPTER_REPO,
                subfolder=IP_ADAPTER_IMAGE_ENCODER_SUBFOLDER,
                torch_dtype=torch.float16,
            )
            self.pipe = StableDiffusionXLControlNetPipeline.from_pretrained(
                self.base_model,
                controlnet=controlnet,
                image_encoder=image_encoder,
                torch_dtype=torch.float16,
            )
            self.pipe.load_ip_adapter(
                IP_ADAPTER_REPO,
                subfolder=IP_ADAPTER_SUBFOLDER,
                weight_name=IP_ADAPTER_WEIGHT_NAME,
                image_encoder_folder=None,
            )
            self.pipe.to("cuda")
            weights_vol.commit()

        @modal.fastapi_endpoint(method="POST", docs=True)
        def generate(self, payload: dict[str, Any], request: Request) -> JSONResponse:
            import torch

            expected_secret = os.environ.get("GEEK_INK_MODAL_API_KEY", "")
            if not verify_bearer_token(request.headers.get("authorization"), expected_secret):
                return JSONResponse(status_code=401, content={"detail": "Unauthorized"})

            try:
                req = GenerateRequestPayload.model_validate(payload)
            except ValidationError as exc:
                return JSONResponse(status_code=422, content={"detail": exc.errors()})

            try:
                if req.subject_image_b64 is not None:
                    subject_bytes = decode_b64_image(req.subject_image_b64)
                    canny_bytes = extract_canny_edges_rgb(subject_bytes, req.width, req.height)
                    with Image.open(io.BytesIO(canny_bytes)) as edge_img:
                        control_image = edge_img.convert("RGB")
                    controlnet_scale = req.controlnet_scale
                else:
                    control_image = Image.new("RGB", (req.width, req.height), (0, 0, 0))
                    controlnet_scale = 0.0

                style_pil_images: list[Image.Image] = []
                for raw_style in req.style_images_b64[:MAX_STYLE_IMAGES]:
                    style_bytes = decode_b64_image(raw_style)
                    with Image.open(io.BytesIO(style_bytes)) as style_img:
                        style_pil_images.append(style_img.convert("RGB"))
            except (ValueError, UnidentifiedImageError, OSError) as exc:
                return JSONResponse(status_code=422, content={"detail": str(exc)})

            if not style_pil_images:
                ip_adapter_image: Image.Image | list[list[Image.Image]] = Image.new(
                    "RGB", (224, 224), (255, 255, 255)
                )
                self.pipe.set_ip_adapter_scale(0.0)
            elif len(style_pil_images) == 1:
                ip_adapter_image = style_pil_images[0]
                self.pipe.set_ip_adapter_scale(build_instantstyle_scale(req.style_scale))
            else:
                # Diffusers expects one outer entry per loaded IP-Adapter; a flat list
                # would be misinterpreted as multiple adapters instead of multiple refs.
                ip_adapter_image = [style_pil_images]
                self.pipe.set_ip_adapter_scale(build_instantstyle_scale(req.style_scale))

            seed = req.seed if req.seed is not None else secrets.randbelow(2**31)
            generator = torch.Generator("cuda").manual_seed(seed)
            started = time.perf_counter()
            result = self.pipe(
                prompt=req.prompt,
                negative_prompt=req.negative_prompt,
                image=control_image,
                ip_adapter_image=ip_adapter_image,
                width=req.width,
                height=req.height,
                num_inference_steps=req.steps,
                guidance_scale=req.guidance_scale,
                controlnet_conditioning_scale=controlnet_scale,
                generator=generator,
            )
            elapsed = time.perf_counter() - started

            output_buffer = io.BytesIO()
            result.images[0].save(output_buffer, format="PNG")
            response = GenerateResponsePayload(
                image_b64=base64.b64encode(output_buffer.getvalue()).decode("ascii"),
                seed=seed,
                elapsed_seconds=round(elapsed, 4),
                base_model=self.base_model,
            )
            return JSONResponse(status_code=200, content=response.model_dump())
