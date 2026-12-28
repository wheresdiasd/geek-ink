"""Pure domain models for catalogs, briefs, prompts, providers, and runs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OutputMode = Literal["flash_sheet", "on_skin"]
Placement = Literal[
    "forearm",
    "upper_arm_sleeve",
    "calf",
    "shoulder_blade",
    "chest",
    "thigh",
]
ReferenceRole = Literal["subject", "style"]
ItemStatus = Literal["pending", "completed", "failed", "skipped"]
LintSeverity = Literal["error", "warning"]


class DomainModel(BaseModel):
    """Base immutable model rejecting unexpected keys."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class CharacterSpec(DomainModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    universe_id: str = Field(min_length=1)
    visual_motifs: list[str] = Field(min_length=1)
    iconic_props: list[str] = Field(min_length=1)
    color_cues: list[str] = Field(min_length=1)
    pinterest_queries: list[str] = Field(min_length=1)


class Universe(DomainModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    description: str = Field(min_length=1)
    characters: list[CharacterSpec] = Field(min_length=1)


class StyleDNA(DomainModel):
    substyle: str = Field(min_length=1)
    linework: str = Field(min_length=1)
    shading: str = Field(min_length=1)
    color_palette: str = Field(min_length=1)
    composition: str = Field(min_length=1)
    negative_space: str = Field(min_length=1)
    contrast_notes: str = Field(min_length=1)
    skin_flow_notes: str = Field(min_length=1)


class ArtistStyleProfile(DomainModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    handle: str = Field(min_length=1)
    instagram_url: str = ""
    category: str = "anime_manga"
    region: str = Field(min_length=1)
    specialties: list[str] = Field(min_length=1)
    style_dna: StyleDNA
    inspiration_notes: str = Field(min_length=1)
    pinterest_queries: list[str] = Field(default_factory=list)
    default_reference_urls: list[str] = Field(default_factory=list)


class PinterestPin(DomainModel):
    pin_id: str = Field(min_length=1)
    title: str
    image_url: str = Field(min_length=1)
    page_url: str = ""
    source: str = Field(min_length=1)
    board_or_query: str = ""


class ReferenceImage(DomainModel):
    role: ReferenceRole
    source: str = Field(min_length=1)
    label: str = Field(min_length=1)
    local_path: str | None = None
    source_url: str | None = None
    attribution: str = ""


class TattooBrief(DomainModel):
    brief_id: str = Field(min_length=1)
    date: str = Field(min_length=1)
    character: CharacterSpec
    universe: Universe
    artist: ArtistStyleProfile
    placement: Placement
    output_mode: OutputMode
    subject_refs: list[ReferenceImage] = Field(default_factory=list)
    style_refs: list[ReferenceImage] = Field(default_factory=list)


class PromptLintIssue(DomainModel):
    code: str = Field(min_length=1)
    severity: LintSeverity
    message: str = Field(min_length=1)


class CompiledPrompt(DomainModel):
    universal_prompt: str = Field(min_length=1)
    gemini_instruction: str = Field(min_length=1)
    flux_instruction: str = Field(min_length=1)
    whisk_subject: str = Field(min_length=1)
    whisk_scene: str = Field(min_length=1)
    whisk_style: str = Field(min_length=1)
    negative_constraints: list[str] = Field(default_factory=list)
    lint_issues: list[PromptLintIssue] = Field(default_factory=list)


class GenerationRequest(DomainModel):
    brief: TattooBrief
    compiled: CompiledPrompt
    resolution: str = "1K"
    aspect_ratio: str = "3:4"
    output_path: str | None = None


class GenerationResult(DomainModel):
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    image_bytes: bytes
    mime_type: str = Field(min_length=1)
    estimated_cost_usd: float = Field(ge=0.0)
    metadata: dict[str, str] = Field(default_factory=dict)


class RunItemRecord(DomainModel):
    brief_id: str = Field(min_length=1)
    character_id: str = Field(min_length=1)
    universe_id: str = Field(min_length=1)
    artist_id: str = Field(min_length=1)
    placement: Placement
    output_mode: OutputMode
    status: ItemStatus
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    estimated_cost_usd: float = Field(ge=0.0)
    output_image: str | None = None
    prompt_file: str | None = None
    whisk_file: str | None = None
    metadata_file: str | None = None
    error: str | None = None
    reused: bool = False


class RunManifest(DomainModel):
    date: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    count_requested: int = Field(ge=0)
    total_estimated_cost_usd: float = Field(ge=0.0)
    items: list[RunItemRecord] = Field(default_factory=list)
