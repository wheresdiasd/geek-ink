"""Purely synthetic artist fixtures for tests (zero real tattoo artists)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from geek_ink.catalog import Catalog, default_catalog_dir, load_catalog
from geek_ink.domain import ArtistStyleProfile, ArtistWork, StyleDNA


def _synthetic_artists() -> tuple[ArtistStyleProfile, ...]:
    return (
        ArtistStyleProfile(
            id="fixture_comic_grit",
            name="Fixture Comic Grit",
            handle="@fixture.comicgrit",
            instagram_url="https://www.instagram.com/fixture.comicgrit/",
            category="comic_pop_culture",
            region="Testland",
            specialties=[
                "gritty comic ink",
                "graphic novel contrast",
                "dark superhero illustration",
            ],
            style_dna=StyleDNA(
                substyle="gritty graphic-novel comic ink and bold contrast",
                linework=(
                    "bold confident brush-pen contours broken by dry-brush distress and "
                    "angular chisel strokes"
                ),
                shading=(
                    "stark spot-black chiaroscuro masses paired with aggressive angular "
                    "crosshatching and halftone speckles"
                ),
                color_palette=(
                    "restricted gritty duotone or muted vintage comic washes punched by "
                    "one defiant saturated focal hue"
                ),
                composition=(
                    "tight dramatic low-angle bust breaking past jagged ink splatters "
                    "and shattered geometric shards"
                ),
                negative_space=(
                    "hard raw skin cutouts slicing straight through dense black shapes "
                    "for instant two-meter legibility"
                ),
                contrast_notes=(
                    "unapologetic high-contrast graphic-novel lighting favoring "
                    "40 percent solid black against bare skin"
                ),
                skin_flow_notes=(
                    "aligns diagonal slash marks and tapers with natural limb flex lines"
                ),
            ),
            inspiration_notes="Synthetic comic-ink fixture for unit tests.",
            pinterest_queries=["gritty comic book ink chiaroscuro fixture"],
            default_reference_urls=[],
        ),
        ArtistStyleProfile(
            id="fixture_comic_panel",
            name="Fixture Comic Panel",
            handle="@fixture.comicpanel",
            instagram_url="https://www.instagram.com/fixture.comicpanel/",
            category="comic_pop_culture",
            region="Testland",
            specialties=[
                "2D comic panel art",
                "printed page textures",
                "superhero illustration",
            ],
            style_dna=StyleDNA(
                substyle="printed-page 2D comic book panel illustration",
                linework="authentic hand-inked comic nib contours and crisp panel borders",
                shading="classic Ben-Day dot halftones fused with flat spot-black shadows",
                color_palette="vivid flat comic suit tones with warm newsprint cream",
                composition="tilted graphic comic splash page with dynamic gutters",
                negative_space="crisp bare-skin panel gutters separating action beats",
                contrast_notes="bold spot-black shadows beside flat comic fills",
                skin_flow_notes="lays crisp vertical stacks along forearms and calves",
            ),
            inspiration_notes="Synthetic comic-panel fixture for unit tests.",
            pinterest_queries=["2d comic book panel halftone fixture"],
            default_reference_urls=[],
        ),
        ArtistStyleProfile(
            id="fixture_patch_stitch",
            name="Fixture Patch Stitch",
            handle="@fixture.patchstitch",
            instagram_url="https://www.instagram.com/fixture.patchstitch/",
            category="specialty_dark_fantasy",
            region="Testland",
            specialties=[
                "embroidered patch tattoos",
                "woven thread texture",
                "pop-culture icons",
            ],
            style_dna=StyleDNA(
                substyle="realistic embroidered stitched-patch pop-culture tattoos",
                linework="dense directional micro-stitches forming raised merrowed borders",
                shading="directional satin-stitch sheen mimicking woven fabric ridges",
                color_palette="tactile matte thread primaries with subtle filament tones",
                composition="compact woven badge ringed by coiled border stitching",
                negative_space="clean bare skin under a thin contact shadow",
                contrast_notes="crisp stitch highlight ridges beside deep border grooves",
                skin_flow_notes="places rounded patches across flat shoulder and thigh planes",
            ),
            inspiration_notes="Synthetic stitched-patch fixture for unit tests.",
            pinterest_queries=["embroidered stitched patch texture fixture"],
            default_reference_urls=[],
        ),
        ArtistStyleProfile(
            id="fixture_dark_noir",
            name="Fixture Dark Noir",
            handle="@fixture.darknoir",
            instagram_url="https://www.instagram.com/fixture.darknoir/",
            category="specialty_dark_fantasy",
            region="Testland",
            specialties=[
                "black and grey realism",
                "surrealist sci-fi",
                "textural hyper-realism",
            ],
            style_dna=StyleDNA(
                substyle="black-and-grey surrealist sci-fi hyper-realism",
                linework="invisible structural outlines built through tonal value edges",
                shading="smooth black-and-grey washes over pitted steel and stone textures",
                color_palette="monochrome black ink diluted into luminous silver greys",
                composition="monumental sculptural portrait emerging from dark geometry",
                negative_space="bare skin planes preserving directional rim light",
                contrast_notes="deep matte carbon blacks behind sculpted armor crevices",
                skin_flow_notes="contours smoothly over upper arm sleeve musculature",
            ),
            inspiration_notes="Synthetic dark-noir fixture for unit tests.",
            pinterest_queries=["black and grey surrealist sci fi fixture"],
            default_reference_urls=[],
        ),
        ArtistStyleProfile(
            id="fixture_fine_manga",
            name="Fixture Fine Manga",
            handle="@fixture.finemanga",
            instagram_url="https://www.instagram.com/fixture.finemanga/",
            category="anime_manga",
            region="Testland",
            specialties=[
                "manga panel fine-line",
                "dark pop culture",
                "delicate horror anime",
            ],
            style_dna=StyleDNA(
                substyle="crisp manga-panel fine-line and dark pop culture",
                linework="surgical single-needle precision inkwork with tapered feathers",
                shading="delicate stipple gradients and fine parallel manga hatching",
                color_palette="crisp black ink with optional crimson accents",
                composition="rectangular torn manga frames intersecting open silhouettes",
                negative_space="wide un-inked skin zones preserving micro-line clarity",
                contrast_notes="high readability between jet-black anchors and grey wash",
                skin_flow_notes="places crisp vertical panels along forearm planes",
            ),
            inspiration_notes="Synthetic fine-manga fixture for unit tests.",
            pinterest_queries=["fine line manga panel blackwork fixture"],
            default_reference_urls=[],
        ),
        ArtistStyleProfile(
            id="fixture_pixel_retro",
            name="Fixture Pixel Retro",
            handle="@fixture.pixelretro",
            instagram_url="https://www.instagram.com/fixture.pixelretro/",
            category="video_games_ghibli",
            region="Testland",
            specialties=[
                "8-bit and 16-bit pixel art",
                "retro gaming sprites",
                "evolution mashups",
            ],
            style_dna=StyleDNA(
                substyle="crisp 8-bit and 16-bit pixel-art video game nostalgia",
                linework="exact grid-aligned square pixel boundaries with zero blur",
                shading="flat pixel color tiles using limited-palette dithering",
                color_palette="retro arcade primaries with crisp white pixel highlights",
                composition="clean iconic sprite icon framed on chest or ankle",
                negative_space="unbroken open skin around stepped pixel borders",
                contrast_notes="high stepped tile contrast after healing",
                skin_flow_notes="centers flat sprite grids on minimal-curve chest planes",
            ),
            inspiration_notes="Synthetic pixel-retro fixture for unit tests.",
            pinterest_queries=["pixel art 8 bit retro sprite fixture"],
            default_reference_urls=[],
        ),
    )


def load_fixture_catalog() -> Catalog:
    """Return real universes paired with purely synthetic artist fixtures."""
    base = load_catalog()
    return Catalog(universes=base.universes, artists=_synthetic_artists())


def build_fixture_works() -> list[ArtistWork]:
    """Return synthetic ArtistWork records referencing only synthetic fixture artists."""
    return [
        ArtistWork(
            work_id="fw_grit_bust",
            artist_id="fixture_comic_grit",
            title="Synthetic Comic Bust",
            universe_tags=["marvel"],
            character_tags=["spider_man"],
            composition_type="bust_portrait",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["halftone", "chiaroscuro", "comic"],
        ),
        ArtistWork(
            work_id="fw_grit_action",
            artist_id="fixture_comic_grit",
            title="Synthetic Action Leap",
            universe_tags=["marvel"],
            character_tags=["spider_man"],
            composition_type="dynamic_action",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["gritty", "ink", "comic"],
        ),
        ArtistWork(
            work_id="fw_grit_panel",
            artist_id="fixture_comic_grit",
            title="Synthetic Panel Spread",
            universe_tags=["marvel"],
            character_tags=[],
            composition_type="panel_collage",
            palette_mode="duotone_accent",
            placement="forearm",
            tattoo_technique_tags=["halftone", "comic"],
        ),
        ArtistWork(
            work_id="fw_panel_flow",
            artist_id="fixture_comic_panel",
            title="Synthetic Limb Flow",
            universe_tags=["marvel"],
            character_tags=["spider_man"],
            composition_type="full_limb_flow",
            palette_mode="full_color",
            placement="forearm",
            tattoo_technique_tags=["halftone", "comic"],
        ),
        ArtistWork(
            work_id="fw_pixel_badge",
            artist_id="fixture_pixel_retro",
            title="Synthetic Sprite Badge",
            universe_tags=["video_games"],
            character_tags=[],
            composition_type="silhouette_badge",
            palette_mode="full_color",
            placement="chest",
            tattoo_technique_tags=["pixel"],
        ),
    ]


def write_fixture_catalog_dir(dest_dir: Path) -> Path:
    """Write repo universes.json and synthetic artists.json into dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(default_catalog_dir() / "universes.json", dest_dir / "universes.json")
    payload = {"artists": [artist.model_dump() for artist in _synthetic_artists()]}
    (dest_dir / "artists.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return dest_dir
