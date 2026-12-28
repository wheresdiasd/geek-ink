"""Image generation provider registry, HTTP adapters, and offline stub renderer."""

from __future__ import annotations

import base64
import io
import mimetypes
import os
import textwrap
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx
from PIL import Image, ImageDraw, ImageFont

from geek_ink.domain import GenerationRequest, GenerationResult, ReferenceImage

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
DEFAULT_MAX_RETRIES = 2

GEMINI_COSTS: dict[str, float] = {"1K": 0.039, "2K": 0.0504, "4K": 0.113}
FAL_COSTS: dict[str, float] = {"1K": 0.04, "2K": 0.06, "4K": 0.10}
BFL_COSTS: dict[str, float] = {"1K": 0.04, "2K": 0.05, "4K": 0.08}
MODAL_COSTS: dict[str, float] = {"1K": 0.0025, "2K": 0.0045, "4K": 0.0080}
STUB_COSTS: dict[str, float] = {"1K": 0.0, "2K": 0.0, "4K": 0.0}

_MODAL_BASE_DIMENSIONS: dict[str, tuple[int, int]] = {
    "3:4": (896, 1152),
    "1:1": (1024, 1024),
    "9:16": (768, 1344),
}
_MODAL_DEFAULT_DIMENSIONS: tuple[int, int] = (896, 1152)
_MODAL_MAX_DIM = 1536
_MODAL_MAX_STYLE_REFS = 3


class ProviderConfigError(RuntimeError):
    """Raised when a provider is missing required configuration or credentials."""


class ProviderRequestError(RuntimeError):
    """Raised when a provider API call fails or returns an invalid payload."""


class ImageProvider(Protocol):
    name: str
    default_model: str

    def estimated_cost_usd(self, resolution: str) -> float:
        ...

    def generate(self, request: GenerationRequest) -> GenerationResult:
        ...


@dataclass(frozen=True)
class ProviderSummary:
    name: str
    env_var: str | None
    default_model: str
    costs: dict[str, float]
    notes: str


PROVIDER_SUMMARIES: tuple[ProviderSummary, ...] = (
    ProviderSummary(
        name="stub",
        env_var=None,
        default_model="pillow-proof-card-v1",
        costs=STUB_COSTS,
        notes="Offline deterministic 1024x1024 proof card generator (zero API cost).",
    ),
    ProviderSummary(
        name="gemini",
        env_var="GEMINI_API_KEY",
        default_model="gemini-3.1-flash-image",
        costs=GEMINI_COSTS,
        notes="Google AI Studio Gemini image model with labeled multi-reference inline parts.",
    ),
    ProviderSummary(
        name="fal",
        env_var="FAL_KEY",
        default_model="fal-ai/flux-pro/kontext/multi",
        costs=FAL_COSTS,
        notes="fal.ai FLUX Kontext multi-image editing endpoint.",
    ),
    ProviderSummary(
        name="bfl",
        env_var="BFL_API_KEY",
        default_model="flux-kontext-pro",
        costs=BFL_COSTS,
        notes="Black Forest Labs async polling FLUX Kontext API.",
    ),
    ProviderSummary(
        name="modal",
        env_var="MODAL_ENDPOINT_URL",
        default_model="stabilityai/stable-diffusion-xl-base-1.0",
        costs=MODAL_COSTS,
        notes="Ungated SDXL/Illustrious with IP-Adapter and ControlNet on Modal L40S.",
    ),
)


def _lookup_cost(table: dict[str, float], resolution: str) -> float:
    return table.get(resolution.upper(), table["1K"])


def _guess_mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    if guessed and guessed.startswith("image/"):
        return guessed
    return "image/png"


def _load_local_image(ref: ReferenceImage) -> tuple[bytes, str] | None:
    if not ref.local_path:
        return None
    path = Path(ref.local_path)
    if not path.is_file():
        return None
    return path.read_bytes(), _guess_mime_type(path)


def _decode_data_uri(uri: str) -> tuple[bytes, str]:
    header, _, payload = uri.partition(",")
    if not payload:
        raise ProviderRequestError("Malformed data URI returned by provider.")
    mime_part = header.removeprefix("data:").split(";")[0] or "image/png"
    try:
        return base64.b64decode(payload), mime_part
    except ValueError as exc:
        raise ProviderRequestError(f"Invalid base64 in data URI: {exc}") from exc


def _send_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
    sleep_fn: Callable[[float], None] = time.sleep,
    **kwargs: Any,
) -> httpx.Response:
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last_error = exc
            if attempt < max_retries:
                sleep_fn(min(0.5 * (2**attempt), 2.0))
                continue
            raise ProviderRequestError(f"HTTP error calling {url}: {exc}") from exc

        if response.status_code in RETRYABLE_STATUS_CODES and attempt < max_retries:
            sleep_fn(min(0.5 * (2**attempt), 2.0))
            continue

        if response.status_code >= 400:
            snippet = response.text[:300]
            raise ProviderRequestError(
                f"Provider returned HTTP {response.status_code} from {url}: {snippet}"
            )
        return response

    raise ProviderRequestError(f"Exhausted retries calling {url}: {last_error}")


def _extract_gemini_inline_image(payload: dict[str, Any]) -> tuple[bytes, str]:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ProviderRequestError("Gemini response missing 'candidates'.")

    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content")
        if not isinstance(content, dict):
            continue
        parts = content.get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                raw_data = str(inline["data"])
                mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/png")
                try:
                    return base64.b64decode(raw_data), mime
                except ValueError as exc:
                    raise ProviderRequestError(
                        f"Invalid base64 image in Gemini response: {exc}"
                    ) from exc

    raise ProviderRequestError("Gemini response did not include inline image data.")


class GeminiImageProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")
        self.default_model = (
            model
            if model is not None
            else os.environ.get("GEEK_INK_GEMINI_MODEL", "gemini-3.1-flash-image")
        )
        self._client = client
        self._sleep_fn = sleep_fn

    def estimated_cost_usd(self, resolution: str) -> float:
        return _lookup_cost(GEMINI_COSTS, resolution)

    def _build_parts(self, request: GenerationRequest) -> list[dict[str, Any]]:
        parts: list[dict[str, Any]] = []
        image_index = 1

        for ref in request.brief.subject_refs:
            loaded = _load_local_image(ref)
            if loaded is not None:
                data, mime = loaded
                parts.append({"text": f"[IMAGE {image_index}: SUBJECT_REFERENCE] {ref.label}"})
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(data).decode("ascii"),
                        }
                    }
                )
                image_index += 1

        for ref in request.brief.style_refs:
            loaded = _load_local_image(ref)
            if loaded is not None:
                data, mime = loaded
                parts.append({"text": f"[IMAGE {image_index}: STYLE_REFERENCE] {ref.label}"})
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(data).decode("ascii"),
                        }
                    }
                )
                image_index += 1

        parts.append({"text": request.compiled.gemini_instruction})
        return parts

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not self._api_key.strip():
            raise ProviderConfigError(
                "GEMINI_API_KEY is required for provider 'gemini'. Set it in your environment."
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.default_model}:generateContent"
        )
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": self._build_parts(request)}],
            "generationConfig": {
                "responseModalities": ["TEXT", "IMAGE"],
                "imageConfig": {
                    "aspectRatio": request.aspect_ratio,
                    "imageSize": request.resolution,
                },
            },
        }

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=120.0)
        try:
            response = _send_with_retry(
                client,
                "POST",
                url,
                headers={"x-goog-api-key": self._api_key},
                json=body,
                sleep_fn=self._sleep_fn,
            )
            payload = response.json()
        except ValueError as exc:
            raise ProviderRequestError(f"Invalid JSON from Gemini API: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        if not isinstance(payload, dict):
            raise ProviderRequestError("Unexpected non-object Gemini response.")
        image_bytes, mime_type = _extract_gemini_inline_image(payload)
        return GenerationResult(
            provider=self.name,
            model=self.default_model,
            image_bytes=image_bytes,
            mime_type=mime_type,
            estimated_cost_usd=self.estimated_cost_usd(request.resolution),
            metadata={"resolution": request.resolution, "aspect_ratio": request.aspect_ratio},
        )


class FalImageProvider:
    name = "fal"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("FAL_KEY", "")
        self.default_model = (
            model
            if model is not None
            else os.environ.get("GEEK_INK_FAL_MODEL", "fal-ai/flux-pro/kontext/multi")
        )
        self._client = client
        self._sleep_fn = sleep_fn

    def estimated_cost_usd(self, resolution: str) -> float:
        return _lookup_cost(FAL_COSTS, resolution)

    def _collect_image_urls(self, request: GenerationRequest) -> list[str]:
        urls: list[str] = []
        for ref in [*request.brief.subject_refs, *request.brief.style_refs]:
            loaded = _load_local_image(ref)
            if loaded is not None:
                data, mime = loaded
                b64 = base64.b64encode(data).decode("ascii")
                urls.append(f"data:{mime};base64,{b64}")
            elif ref.source_url and ref.source_url.startswith(("http://", "https://")):
                urls.append(ref.source_url)
        return urls

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not self._api_key.strip():
            raise ProviderConfigError(
                "FAL_KEY is required for provider 'fal'. Set it in your environment."
            )

        url = f"https://fal.run/{self.default_model}"
        image_urls = self._collect_image_urls(request)
        body: dict[str, Any] = {
            "prompt": request.compiled.flux_instruction,
            "aspect_ratio": request.aspect_ratio,
        }
        if image_urls:
            body["image_urls"] = image_urls

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=120.0, follow_redirects=True)
        try:
            response = _send_with_retry(
                client,
                "POST",
                url,
                headers={"Authorization": f"Key {self._api_key}"},
                json=body,
                sleep_fn=self._sleep_fn,
            )
            payload = response.json()
            if not isinstance(payload, dict):
                raise ProviderRequestError("Unexpected non-object response from fal.ai.")

            result_url = self._extract_result_url(payload)
            if result_url.startswith("data:"):
                image_bytes, mime_type = _decode_data_uri(result_url)
            else:
                img_resp = _send_with_retry(
                    client,
                    "GET",
                    result_url,
                    sleep_fn=self._sleep_fn,
                )
                image_bytes = img_resp.content
                mime_type = img_resp.headers.get("content-type", "image/png").split(";")[0]
        except ValueError as exc:
            raise ProviderRequestError(f"Invalid JSON from fal.ai: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        return GenerationResult(
            provider=self.name,
            model=self.default_model,
            image_bytes=image_bytes,
            mime_type=mime_type,
            estimated_cost_usd=self.estimated_cost_usd(request.resolution),
            metadata={"resolution": request.resolution, "aspect_ratio": request.aspect_ratio},
        )

    @staticmethod
    def _extract_result_url(payload: dict[str, Any]) -> str:
        images = payload.get("images")
        if isinstance(images, list) and images and isinstance(images[0], dict):
            url = images[0].get("url")
            if url:
                return str(url)
        image = payload.get("image")
        if isinstance(image, dict) and image.get("url"):
            return str(image["url"])
        raise ProviderRequestError("fal.ai response did not contain an output image URL.")


class BflImageProvider:
    name = "bfl"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_poll_attempts: int = 30,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("BFL_API_KEY", "")
        self.default_model = (
            model
            if model is not None
            else os.environ.get("GEEK_INK_BFL_MODEL", "flux-kontext-pro")
        )
        self._client = client
        self._sleep_fn = sleep_fn
        self._max_poll_attempts = max_poll_attempts

    def estimated_cost_usd(self, resolution: str) -> float:
        return _lookup_cost(BFL_COSTS, resolution)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not self._api_key.strip():
            raise ProviderConfigError(
                "BFL_API_KEY is required for provider 'bfl'. Set it in your environment."
            )

        body: dict[str, Any] = {
            "prompt": request.compiled.flux_instruction,
            "aspect_ratio": request.aspect_ratio,
        }
        local_images: list[str] = []
        for ref in [*request.brief.subject_refs, *request.brief.style_refs]:
            loaded = _load_local_image(ref)
            if loaded is not None:
                data, _ = loaded
                local_images.append(base64.b64encode(data).decode("ascii"))
        if local_images:
            body["input_image"] = local_images[0]
        if len(local_images) > 1:
            body["input_image_2"] = local_images[1]

        submit_url = f"https://api.bfl.ai/v1/{self.default_model}"
        headers = {"x-key": self._api_key}

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=120.0, follow_redirects=True)
        try:
            submit_resp = _send_with_retry(
                client,
                "POST",
                submit_url,
                headers=headers,
                json=body,
                sleep_fn=self._sleep_fn,
            )
            submit_payload = submit_resp.json()
            if not isinstance(submit_payload, dict):
                raise ProviderRequestError("Unexpected non-object response from BFL submit.")

            polling_url = str(submit_payload.get("polling_url") or "")
            if not polling_url:
                task_id = str(submit_payload.get("id") or "")
                if not task_id:
                    raise ProviderRequestError("BFL response missing 'polling_url' and 'id'.")
                polling_url = f"https://api.bfl.ai/v1/get_result?id={task_id}"

            sample_url = ""
            for _ in range(self._max_poll_attempts):
                poll_resp = _send_with_retry(
                    client,
                    "GET",
                    polling_url,
                    headers=headers,
                    sleep_fn=self._sleep_fn,
                )
                poll_payload = poll_resp.json()
                if not isinstance(poll_payload, dict):
                    raise ProviderRequestError("Unexpected non-object response from BFL poll.")
                status = str(poll_payload.get("status") or "")
                if status == "Ready":
                    result = poll_payload.get("result")
                    if isinstance(result, dict) and result.get("sample"):
                        sample_url = str(result["sample"])
                        break
                    raise ProviderRequestError("BFL job Ready but missing 'result.sample'.")
                if status in {"Error", "Failed", "Request Moderated", "Content Moderated"}:
                    raise ProviderRequestError(f"BFL generation failed with status '{status}'.")
                self._sleep_fn(0.5)

            if not sample_url:
                raise ProviderRequestError("Timed out polling BFL generation result.")

            img_resp = _send_with_retry(
                client,
                "GET",
                sample_url,
                sleep_fn=self._sleep_fn,
            )
            image_bytes = img_resp.content
            mime_type = img_resp.headers.get("content-type", "image/png").split(";")[0]
        except ValueError as exc:
            raise ProviderRequestError(f"Invalid JSON from BFL API: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        return GenerationResult(
            provider=self.name,
            model=self.default_model,
            image_bytes=image_bytes,
            mime_type=mime_type,
            estimated_cost_usd=self.estimated_cost_usd(request.resolution),
            metadata={"resolution": request.resolution, "aspect_ratio": request.aspect_ratio},
        )


def _parse_float_env(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ProviderConfigError(f"Invalid float for {name}: {raw!r}") from exc


def _parse_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ProviderConfigError(f"Invalid int for {name}: {raw!r}") from exc


def _resolve_modal_dimensions(aspect_ratio: str, resolution: str) -> tuple[int, int]:
    width, height = _MODAL_BASE_DIMENSIONS.get(aspect_ratio, _MODAL_DEFAULT_DIMENSIONS)
    if resolution.upper() == "2K":
        scaled_w = (round(width * 1.25) // 64) * 64
        scaled_h = (round(height * 1.25) // 64) * 64
        if scaled_w <= _MODAL_MAX_DIM and scaled_h <= _MODAL_MAX_DIM:
            return scaled_w, scaled_h
    return width, height


class ModalImageProvider:
    name = "modal"
    default_model = "stabilityai/stable-diffusion-xl-base-1.0"

    def __init__(
        self,
        endpoint_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        style_scale: float | None = None,
        controlnet_scale: float | None = None,
        steps: int | None = None,
        client: httpx.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._endpoint_url = (
            endpoint_url if endpoint_url is not None else os.environ.get("MODAL_ENDPOINT_URL", "")
        )
        self._api_key = (
            api_key if api_key is not None else os.environ.get("GEEK_INK_MODAL_API_KEY", "")
        )
        if model is not None:
            self.default_model = model
        self._style_scale = (
            style_scale
            if style_scale is not None
            else _parse_float_env("GEEK_INK_MODAL_STYLE_SCALE", 0.85)
        )
        self._controlnet_scale = (
            controlnet_scale
            if controlnet_scale is not None
            else _parse_float_env("GEEK_INK_MODAL_CONTROLNET_SCALE", 0.55)
        )
        self._steps = steps if steps is not None else _parse_int_env("GEEK_INK_MODAL_STEPS", 30)
        self._client = client
        self._sleep_fn = sleep_fn

    def estimated_cost_usd(self, resolution: str) -> float:
        return _lookup_cost(MODAL_COSTS, resolution)

    def _encode_subject_ref(self, request: GenerationRequest) -> str | None:
        for ref in request.brief.subject_refs:
            loaded = _load_local_image(ref)
            if loaded is not None:
                data, _ = loaded
                return base64.b64encode(data).decode("ascii")
        return None

    def _encode_style_refs(self, request: GenerationRequest) -> list[str]:
        encoded: list[str] = []
        for ref in request.brief.style_refs:
            if len(encoded) >= _MODAL_MAX_STYLE_REFS:
                break
            loaded = _load_local_image(ref)
            if loaded is not None:
                data, _ = loaded
                encoded.append(base64.b64encode(data).decode("ascii"))
        return encoded

    def generate(self, request: GenerationRequest) -> GenerationResult:
        endpoint_url = self._endpoint_url.strip()
        if not endpoint_url:
            raise ProviderConfigError(
                "MODAL_ENDPOINT_URL is required for provider 'modal'. Set it in your environment."
            )
        api_key = self._api_key.strip()
        if not api_key:
            raise ProviderConfigError(
                "GEEK_INK_MODAL_API_KEY is required for provider 'modal'. "
                "Set it in your environment."
            )

        width, height = _resolve_modal_dimensions(request.aspect_ratio, request.resolution)
        body: dict[str, Any] = {
            "prompt": request.compiled.universal_prompt,
            "negative_prompt": ", ".join(request.compiled.negative_constraints),
            "subject_image_b64": self._encode_subject_ref(request),
            "style_images_b64": self._encode_style_refs(request),
            "width": width,
            "height": height,
            "steps": self._steps,
            "guidance_scale": 7.0,
            "controlnet_scale": self._controlnet_scale,
            "style_scale": self._style_scale,
        }

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=300.0, follow_redirects=True)
        try:
            response = _send_with_retry(
                client,
                "POST",
                endpoint_url,
                headers={"Authorization": f"Bearer {api_key}"},
                json=body,
                sleep_fn=self._sleep_fn,
            )
            payload = response.json()
        except ValueError as exc:
            raise ProviderRequestError(f"Invalid JSON from Modal endpoint: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        if not isinstance(payload, dict):
            raise ProviderRequestError("Unexpected non-object Modal response.")
        raw_image = payload.get("image_b64")
        if not isinstance(raw_image, str) or not raw_image.strip():
            raise ProviderRequestError("Modal response missing 'image_b64'.")
        try:
            image_bytes = base64.b64decode(raw_image)
        except ValueError as exc:
            raise ProviderRequestError(f"Invalid base64 image in Modal response: {exc}") from exc

        mime_type = str(payload.get("mime_type") or "image/png")
        model = str(payload.get("base_model") or self.default_model)
        metadata: dict[str, str] = {
            "resolution": request.resolution,
            "aspect_ratio": request.aspect_ratio,
            "width": str(width),
            "height": str(height),
        }
        for key in ("seed", "elapsed_seconds", "gpu"):
            if payload.get(key) is not None:
                metadata[key] = str(payload[key])

        return GenerationResult(
            provider=self.name,
            model=model,
            image_bytes=image_bytes,
            mime_type=mime_type,
            estimated_cost_usd=self.estimated_cost_usd(request.resolution),
            metadata=metadata,
        )


class StubImageProvider:
    """Deterministic offline provider rendering a 1024x1024 dark-studio proof card."""

    name = "stub"
    default_model = "pillow-proof-card-v1"

    def estimated_cost_usd(self, resolution: str) -> float:
        return 0.0

    def generate(self, request: GenerationRequest) -> GenerationResult:
        brief = request.brief
        dna = brief.artist.style_dna
        size = 1024

        image = Image.new("RGB", (size, size), (14, 16, 22))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default()

        accent = (232, 93, 74) if brief.output_mode == "on_skin" else (78, 205, 196)
        draw.rectangle((28, 28, size - 28, size - 28), outline=(52, 60, 78), width=3)
        draw.rectangle((48, 48, size - 48, 128), fill=(24, 28, 38), outline=accent, width=2)

        y = 70
        draw.text((70, y), f"GEEK INK  |  STUB PROOF CARD  |  {brief.date}", fill=accent, font=font)
        draw.text(
            (70, y + 24),
            f"MODE: {brief.output_mode.upper()}   PLACEMENT: {brief.placement.upper()}   "
            f"RES: {request.resolution}",
            fill=(208, 214, 224),
            font=font,
        )

        y = 166
        draw.text(
            (64, y),
            f"CHARACTER: {brief.character.name} ({brief.universe.name})",
            fill=(248, 250, 252),
            font=font,
        )
        y += 30
        draw.text(
            (64, y),
            f"ARTIST STYLE: {brief.artist.name} ({brief.artist.handle})",
            fill=(226, 232, 240),
            font=font,
        )
        y += 26
        draw.text((64, y), f"SUBSTYLE: {dna.substyle}", fill=(166, 178, 198), font=font)

        y += 42
        draw.line([64, y, size - 64, y], fill=(48, 56, 74), width=2)
        y += 22

        draw.text(
            (64, y),
            f"SUBJECT REFS ({len(brief.subject_refs)}):",
            fill=accent,
            font=font,
        )
        y += 20
        for idx, ref in enumerate(brief.subject_refs, start=1):
            label = textwrap.shorten(
                f"[{idx}] {ref.source}: {ref.label}",
                width=98,
                placeholder="...",
            )
            draw.text((80, y), label, fill=(214, 222, 234), font=font)
            y += 18
        if not brief.subject_refs:
            draw.text((80, y), "(none attached)", fill=(130, 140, 158), font=font)
            y += 18

        y += 12
        draw.text(
            (64, y),
            f"STYLE REFS ({len(brief.style_refs)}):",
            fill=accent,
            font=font,
        )
        y += 20
        for idx, ref in enumerate(brief.style_refs, start=1):
            label = textwrap.shorten(
                f"[{idx}] {ref.source}: {ref.label}",
                width=98,
                placeholder="...",
            )
            draw.text((80, y), label, fill=(214, 222, 234), font=font)
            y += 18
        if not brief.style_refs:
            draw.text((80, y), "(none attached)", fill=(130, 140, 158), font=font)
            y += 18

        y += 22
        draw.rectangle((64, y, size - 64, size - 96), fill=(20, 24, 34), outline=(45, 52, 68))
        preview_y = y + 20
        draw.text((82, preview_y), "COMPILED PROMPT PREVIEW:", fill=accent, font=font)
        preview_y += 26

        preview_text = textwrap.shorten(
            " ".join(request.compiled.universal_prompt.split()),
            width=1800,
            placeholder="...",
        )
        wrapped_lines = textwrap.wrap(preview_text, width=116)
        for line in wrapped_lines[:24]:
            draw.text((82, preview_y), line, fill=(192, 200, 214), font=font)
            preview_y += 18

        draw.text(
            (64, size - 66),
            f"BRIEF ID: {brief.brief_id}  |  LINT ISSUES: {len(request.compiled.lint_issues)}  |  "
            "COST: $0.0000",
            fill=(138, 150, 170),
            font=font,
        )

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return GenerationResult(
            provider=self.name,
            model=self.default_model,
            image_bytes=buffer.getvalue(),
            mime_type="image/png",
            estimated_cost_usd=0.0,
            metadata={"resolution": "1024x1024", "brief_id": brief.brief_id},
        )


PROVIDER_REGISTRY: dict[str, Callable[..., ImageProvider]] = {
    "stub": StubImageProvider,
    "gemini": GeminiImageProvider,
    "fal": FalImageProvider,
    "bfl": BflImageProvider,
    "modal": ModalImageProvider,
}


def get_provider(
    name: str,
    *,
    client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ImageProvider:
    if name not in PROVIDER_REGISTRY:
        supported = ", ".join(sorted(PROVIDER_REGISTRY))
        raise ProviderConfigError(
            f"Unknown provider '{name}'. Supported providers: {supported}"
        )
    if name == "stub":
        return StubImageProvider()
    factory = PROVIDER_REGISTRY[name]
    return factory(client=client, sleep_fn=sleep_fn)
