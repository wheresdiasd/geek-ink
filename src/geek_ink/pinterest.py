"""Pinterest reference discovery adapters and safe image downloader."""

from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

import httpx
from PIL import Image, UnidentifiedImageError

from geek_ink.domain import PinterestPin, ReferenceImage

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_IMG_SRC_RE = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.IGNORECASE)
_PINIMG_SIZE_RE = re.compile(r"(https?://i\.pinimg\.com/)(?:236x|474x)(/)", re.IGNORECASE)
_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


class PinterestConfigError(RuntimeError):
    """Raised when a Pinterest adapter requires credentials that are missing."""


class PinterestRequestError(RuntimeError):
    """Raised when fetching, parsing, or validating Pinterest data fails."""


class PinterestSource(Protocol):
    name: str

    def fetch(self, target: str, limit: int = 10) -> list[PinterestPin]:
        ...


def upgrade_pinimg_url(url: str) -> str:
    """Upgrade low-res i.pinimg.com thumbnails (/236x/, /474x/) to /736x/."""
    return _PINIMG_SIZE_RE.sub(r"\g<1>736x\g<2>", url)


def sanitize_filename(raw: str, fallback: str = "pin") -> str:
    """Produce a filesystem-safe filename stem with no path separators or traversal."""
    base = Path(raw).name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = fallback
    return cleaned[:80]


def _extract_image_from_html(description: str) -> str | None:
    match = _IMG_SRC_RE.search(html.unescape(description))
    if match:
        return upgrade_pinimg_url(match.group(1).strip())
    return None


def parse_rss_xml(xml_text: str, target: str, limit: int = 10) -> list[PinterestPin]:
    """Parse Pinterest board RSS XML into typed PinterestPin entries."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise PinterestRequestError(f"Invalid RSS XML from '{target}': {exc}") from exc

    items = root.findall("./channel/item")
    pins: list[PinterestPin] = []
    for idx, item in enumerate(items):
        if len(pins) >= limit:
            break
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        description = item.findtext("description") or ""
        guid = (item.findtext("guid") or "").strip()
        image_url = _extract_image_from_html(description)
        if not image_url:
            continue

        pin_id = _pin_id_from_link(guid or link or image_url, idx)
        pins.append(
            PinterestPin(
                pin_id=pin_id,
                title=title or pin_id,
                image_url=image_url,
                page_url=link,
                source="rss",
                board_or_query=target,
            )
        )
    return pins


def _pin_id_from_link(link: str, index: int) -> str:
    match = re.search(r"/pin/([^/?#]+)", link)
    if match:
        return sanitize_filename(match.group(1))
    digest = hashlib.sha256(link.encode("utf-8")).hexdigest()[:12]
    return f"pin_{index}_{digest}"


class RssPinterestSource:
    name = "rss"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client

    def fetch(self, target: str, limit: int = 10) -> list[PinterestPin]:
        url = target.strip()
        if not url.endswith(".rss"):
            url = url.rstrip("/") + ".rss"
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise PinterestRequestError(f"Invalid Pinterest RSS URL: {target}")

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=20.0, follow_redirects=True)
        try:
            response = client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise PinterestRequestError(f"Failed to fetch Pinterest RSS '{url}': {exc}") from exc
        finally:
            if owns_client:
                client.close()

        return parse_rss_xml(response.text, target=url, limit=limit)


class SerpApiPinterestSource:
    name = "serpapi"

    def __init__(
        self,
        api_key: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.environ.get("SERPAPI_API_KEY", "")
        self._client = client

    def fetch(self, target: str, limit: int = 10) -> list[PinterestPin]:
        if not self._api_key.strip():
            raise PinterestConfigError(
                "SERPAPI_API_KEY is required for source 'serpapi'. Set it in your environment."
            )

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=20.0)
        try:
            response = client.get(
                "https://serpapi.com/search.json",
                params={
                    "engine": "pinterest",
                    "q": target,
                    "api_key": self._api_key,
                },
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PinterestRequestError(f"SerpApi Pinterest search failed: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        results = payload.get("pin_results") or payload.get("pins") or []
        if not isinstance(results, list):
            raise PinterestRequestError("Unexpected SerpApi payload: missing list of pins")

        pins: list[PinterestPin] = []
        for idx, item in enumerate(results):
            if len(pins) >= limit:
                break
            if not isinstance(item, dict):
                continue
            image_url = str(item.get("image") or item.get("thumbnail") or "").strip()
            if not image_url:
                continue
            page_url = str(item.get("link") or item.get("pin_url") or "").strip()
            raw_id = str(item.get("id") or _pin_id_from_link(page_url or image_url, idx))
            pins.append(
                PinterestPin(
                    pin_id=sanitize_filename(raw_id),
                    title=str(item.get("title") or raw_id).strip(),
                    image_url=upgrade_pinimg_url(image_url),
                    page_url=page_url,
                    source="serpapi",
                    board_or_query=target,
                )
            )
        return pins


class ApiV5PinterestSource:
    """Official Pinterest API v5 adapter for user-owned boards.

    Pinterest API v5 does not provide open global keyword search over public pins.
    Use this adapter with a board_id you own, or use 'rss'/'serpapi' for discovery.
    """

    name = "api_v5"

    def __init__(
        self,
        access_token: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._access_token = (
            access_token
            if access_token is not None
            else os.environ.get("PINTEREST_ACCESS_TOKEN", "")
        )
        self._client = client

    def fetch(self, target: str, limit: int = 10) -> list[PinterestPin]:
        if not self._access_token.strip():
            raise PinterestConfigError(
                "PINTEREST_ACCESS_TOKEN is required for source 'api_v5'. "
                "Set it in your environment."
            )
        board_id = target.strip()
        if not board_id:
            raise PinterestRequestError("Board id is required for source 'api_v5'.")

        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=20.0)
        try:
            response = client.get(
                f"https://api.pinterest.com/v5/boards/{board_id}/pins",
                params={"page_size": max(1, min(limit, 100))},
                headers={"Authorization": f"Bearer {self._access_token}"},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PinterestRequestError(f"Pinterest API v5 request failed: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        items = payload.get("items") or []
        if not isinstance(items, list):
            raise PinterestRequestError("Unexpected Pinterest API v5 payload: missing 'items'")

        pins: list[PinterestPin] = []
        for item in items:
            if len(pins) >= limit:
                break
            if not isinstance(item, dict):
                continue
            media_raw = item.get("media")
            media = media_raw if isinstance(media_raw, dict) else {}
            images_raw = media.get("images")
            images = images_raw if isinstance(images_raw, dict) else {}
            chosen_url = ""
            for size_key in ("1200x", "736x", "600x", "400x300", "150x150"):
                candidate = images.get(size_key)
                if isinstance(candidate, dict) and candidate.get("url"):
                    chosen_url = str(candidate["url"])
                    break
            if not chosen_url:
                continue
            pin_id = sanitize_filename(str(item.get("id") or ""))
            pins.append(
                PinterestPin(
                    pin_id=pin_id,
                    title=str(item.get("title") or item.get("description") or pin_id).strip(),
                    image_url=chosen_url,
                    page_url=str(item.get("link") or f"https://www.pinterest.com/pin/{pin_id}/"),
                    source="api_v5",
                    board_or_query=board_id,
                )
            )
        return pins


class LocalPinterestSource:
    name = "local"

    def fetch(self, target: str, limit: int = 10) -> list[PinterestPin]:
        path = Path(target)
        if not path.exists():
            raise PinterestRequestError(f"Local Pinterest path not found: {path}")

        if path.is_file() and path.suffix.lower() == ".json":
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise PinterestRequestError(f"Invalid JSON in {path}: {exc}") from exc
            entries = raw.get("pins") if isinstance(raw, dict) else raw
            if not isinstance(entries, list):
                raise PinterestRequestError(
                    f"Expected a JSON list or object with 'pins' in {path}"
                )
            pins: list[PinterestPin] = []
            for idx, entry in enumerate(entries):
                if len(pins) >= limit:
                    break
                if not isinstance(entry, dict):
                    continue
                image_url = str(entry.get("image_url") or "").strip()
                if not image_url:
                    continue
                pins.append(
                    PinterestPin(
                        pin_id=sanitize_filename(str(entry.get("pin_id") or f"local_{idx}")),
                        title=str(entry.get("title") or f"local_{idx}"),
                        image_url=image_url,
                        page_url=str(entry.get("page_url") or ""),
                        source=str(entry.get("source") or "local"),
                        board_or_query=str(entry.get("board_or_query") or str(path)),
                    )
                )
            return pins

        if path.is_dir():
            files = sorted(
                p for p in path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
            )
            pins = []
            for file_path in files[:limit]:
                pins.append(
                    PinterestPin(
                        pin_id=sanitize_filename(file_path.stem),
                        title=file_path.stem.replace("_", " ").replace("-", " "),
                        image_url=str(file_path.resolve()),
                        page_url="",
                        source="local",
                        board_or_query=str(path),
                    )
                )
            return pins

        raise PinterestRequestError(
            f"Unsupported local Pinterest target '{path}'. Provide a .json file or image directory."
        )


PINTEREST_SOURCES: dict[str, Callable[..., PinterestSource]] = {
    "rss": RssPinterestSource,
    "serpapi": SerpApiPinterestSource,
    "api_v5": ApiV5PinterestSource,
    "local": LocalPinterestSource,
}


def get_pinterest_source(
    source_name: str,
    client: httpx.Client | None = None,
) -> PinterestSource:
    if source_name not in PINTEREST_SOURCES:
        supported = ", ".join(sorted(PINTEREST_SOURCES))
        raise PinterestRequestError(
            f"Unknown Pinterest source '{source_name}'. Supported sources: {supported}"
        )
    factory = PINTEREST_SOURCES[source_name]
    if source_name == "local":
        return factory()
    return factory(client=client)


def _verify_image_bytes(data: bytes) -> str:
    try:
        with Image.open(io.BytesIO(data)) as img:
            img_format = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise PinterestRequestError(f"Downloaded reference is not a valid image: {exc}") from exc

    ext_map = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
    return ext_map.get(img_format, ".png")


def download_reference(
    pin: PinterestPin,
    dest_dir: Path,
    client: httpx.Client | None = None,
) -> ReferenceImage:
    """Download or copy a pin image safely, verify bytes with Pillow, and return ReferenceImage."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    parsed = urlparse(pin.image_url)

    if parsed.scheme in {"http", "https"}:
        owns_client = client is None
        http_client = client or httpx.Client(timeout=20.0, follow_redirects=True)
        try:
            response = http_client.get(pin.image_url)
            response.raise_for_status()
            data = response.content
        except httpx.HTTPError as exc:
            raise PinterestRequestError(
                f"Failed to download reference image '{pin.image_url}': {exc}"
            ) from exc
        finally:
            if owns_client:
                http_client.close()
    else:
        local_src = Path(pin.image_url)
        if not local_src.is_file():
            raise PinterestRequestError(f"Local reference image not found: {local_src}")
        data = local_src.read_bytes()

    ext = _verify_image_bytes(data)
    safe_stem = sanitize_filename(pin.pin_id, fallback="ref")
    dest_path = (dest_dir / f"{safe_stem}{ext}").resolve()
    if dest_dir.resolve() not in dest_path.parents:
        raise PinterestRequestError(f"Unsafe destination path rejected for pin '{pin.pin_id}'")

    tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")
    tmp_path.write_bytes(data)
    tmp_path.replace(dest_path)

    return ReferenceImage(
        role="subject",
        source=pin.source,
        label=pin.title,
        local_path=str(dest_path),
        source_url=pin.page_url or pin.image_url,
        attribution=f"pin:{pin.pin_id}",
    )
