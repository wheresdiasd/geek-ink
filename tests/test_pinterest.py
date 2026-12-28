"""Tests for Pinterest discovery adapters and safe reference downloading."""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from geek_ink.domain import PinterestPin
from geek_ink.pinterest import (
    PinterestConfigError,
    PinterestRequestError,
    download_reference,
    get_pinterest_source,
    parse_rss_xml,
    sanitize_filename,
    upgrade_pinimg_url,
)

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Tattoo Refs</title>
    <item>
      <title>Guts manga panel</title>
      <link>https://www.pinterest.com/pin/123456789/</link>
      <description>
        &lt;a href="https://www.pinterest.com/pin/123456789/"&gt;
        &lt;img src="https://i.pinimg.com/236x/ab/cd/ef.jpg" /&gt;&lt;/a&gt;
      </description>
    </item>
    <item>
      <title>Eva Unit 01</title>
      <link>https://www.pinterest.com/pin/987654321/</link>
      <description>&lt;img src="https://i.pinimg.com/474x/11/22/33.jpg" /&gt;</description>
    </item>
  </channel>
</rss>
"""


def _png_bytes(color: tuple[int, int, int] = (20, 40, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


def test_upgrade_pinimg_url_upgrades_thumbnails_only() -> None:
    assert (
        upgrade_pinimg_url("https://i.pinimg.com/236x/ab/cd.jpg")
        == "https://i.pinimg.com/736x/ab/cd.jpg"
    )
    assert (
        upgrade_pinimg_url("https://i.pinimg.com/474x/ab/cd.jpg")
        == "https://i.pinimg.com/736x/ab/cd.jpg"
    )
    assert (
        upgrade_pinimg_url("https://i.pinimg.com/originals/ab/cd.jpg")
        == "https://i.pinimg.com/originals/ab/cd.jpg"
    )


def test_parse_rss_xml_extracts_and_upgrades_pins() -> None:
    pins = parse_rss_xml(SAMPLE_RSS, target="https://www.pinterest.com/user/board.rss", limit=10)
    assert len(pins) == 2
    assert pins[0].pin_id == "123456789"
    assert pins[0].image_url == "https://i.pinimg.com/736x/ab/cd/ef.jpg"
    assert pins[1].image_url == "https://i.pinimg.com/736x/11/22/33.jpg"
    assert pins[0].source == "rss"


def test_rss_source_fetches_via_httpx_mock_transport() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, text=SAMPLE_RSS)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    source = get_pinterest_source("rss", client=client)
    pins = source.fetch("https://www.pinterest.com/example/geek-ink", limit=1)

    assert seen_urls == ["https://www.pinterest.com/example/geek-ink.rss"]
    assert len(pins) == 1
    assert pins[0].title == "Guts manga panel"


def test_serpapi_and_api_v5_raise_config_error_without_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.delenv("PINTEREST_ACCESS_TOKEN", raising=False)

    with pytest.raises(PinterestConfigError):
        get_pinterest_source("serpapi").fetch("guts manga ink")
    with pytest.raises(PinterestConfigError):
        get_pinterest_source("api_v5").fetch("12345")


def test_serpapi_and_api_v5_parse_mock_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERPAPI_API_KEY", "test-serp-key")
    monkeypatch.setenv("PINTEREST_ACCESS_TOKEN", "test-pin-token")

    def serp_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["api_key"] == "test-serp-key"
        return httpx.Response(
            200,
            json={
                "pin_results": [
                    {
                        "id": "serp_1",
                        "title": "Malenia ink",
                        "image": "https://i.pinimg.com/474x/aa/bb.jpg",
                        "link": "https://www.pinterest.com/pin/serp_1/",
                    }
                ]
            },
        )

    serp_pins = get_pinterest_source(
        "serpapi", client=httpx.Client(transport=httpx.MockTransport(serp_handler))
    ).fetch("malenia ink", limit=5)
    assert len(serp_pins) == 1
    assert serp_pins[0].image_url == "https://i.pinimg.com/736x/aa/bb.jpg"

    def v5_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-pin-token"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "v5_1",
                        "title": "Board Pin",
                        "media": {"images": {"736x": {"url": "https://i.pinimg.com/736x/cc.jpg"}}},
                    }
                ]
            },
        )

    v5_pins = get_pinterest_source(
        "api_v5", client=httpx.Client(transport=httpx.MockTransport(v5_handler))
    ).fetch("board_99", limit=5)
    assert len(v5_pins) == 1
    assert v5_pins[0].pin_id == "v5_1"


def test_local_source_loads_json_and_image_directory(tmp_path: Path) -> None:
    json_path = tmp_path / "pins.json"
    json_path.write_text(
        json.dumps(
            {
                "pins": [
                    {
                        "pin_id": "p1",
                        "title": "Vader",
                        "image_url": "https://i.pinimg.com/736x/vader.jpg",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    json_pins = get_pinterest_source("local").fetch(str(json_path), limit=5)
    assert len(json_pins) == 1
    assert json_pins[0].pin_id == "p1"

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    (img_dir / "eva_01.png").write_bytes(_png_bytes())
    dir_pins = get_pinterest_source("local").fetch(str(img_dir), limit=5)
    assert len(dir_pins) == 1
    assert dir_pins[0].pin_id == "eva_01"


def test_sanitize_filename_strips_traversal() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert "/" not in sanitize_filename("foo/bar\\baz")
    assert sanitize_filename("...") == "pin"


def test_download_reference_verifies_image_bytes(tmp_path: Path) -> None:
    good_pin = PinterestPin(
        pin_id="../evil/pin_42",
        title="Good Ref",
        image_url="https://i.pinimg.com/736x/good.png",
        source="rss",
    )
    good_client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=_png_bytes()))
    )
    ref = download_reference(good_pin, tmp_path / "cache", client=good_client)
    assert ref.local_path is not None
    saved = Path(ref.local_path)
    assert saved.is_file()
    assert saved.parent == (tmp_path / "cache").resolve()
    assert saved.name == "pin_42.png"

    bad_client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"not an image"))
    )
    with pytest.raises(PinterestRequestError, match="not a valid image"):
        download_reference(good_pin, tmp_path / "cache", client=bad_client)
