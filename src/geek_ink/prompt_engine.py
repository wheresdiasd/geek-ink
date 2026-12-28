"""Pure multi-reference tattoo prompt compiler and contradiction linter."""

from __future__ import annotations

from geek_ink.domain import (
    CompiledPrompt,
    OutputMode,
    Placement,
    PromptLintIssue,
    ReferenceImage,
    TattooBrief,
)

PLACEMENT_GUIDANCE: dict[Placement, tuple[str, str]] = {
    "forearm": (
        "inner or outer forearm",
        "Elongated vertical axis following forearm tendon taper with centered focal face "
        "and clean breathing margins at wrist and elbow.",
    ),
    "upper_arm_sleeve": (
        "upper arm sleeve",
        "Cylindrical wrap framing the deltoid cap and tapering toward the bicep crease "
        "with sweeping flow ribbons connecting front and side views.",
    ),
    "calf": (
        "calf",
        "Tall balanced shield composition centered over the gastrocnemius curve "
        "with flared lower elements tapering neatly above the ankle.",
    ),
    "shoulder_blade": (
        "shoulder blade",
        "Asymmetric diagonal silhouette anchoring its primary mass over the flat scapula plane "
        "while secondary wisps reach toward the clavicle edge.",
    ),
    "chest": (
        "chest",
        "Wide grounded pectoral framing mirroring collarbone geometry "
        "with balanced weight radiating away from the sternum centerline.",
    ),
    "thigh": (
        "thigh",
        "Generous vertical canvas supporting bold layered focal forms "
        "that stay upright and undistorted across the front quadriceps sweep.",
    ),
}

MODE_POSITIVE_DIRECTIVES: dict[OutputMode, tuple[str, str]] = {
    "flash_sheet": (
        "clean studio tattoo flash sheet",
        "Render on a flat clean white or light parchment sheet with zero body distortion, "
        "even overhead repro lighting, and stencil-ready outer contours.",
    ),
    "on_skin": (
        "natural studio tattoo photograph on bare skin",
        "Photograph as a settled matte tattoo on clean bare skin conforming naturally "
        "to muscle contour, with soft directional daylight and realistic pigment settling.",
    ),
}

MODE_NEGATIVE_CONSTRAINTS: dict[OutputMode, list[str]] = {
    "flash_sheet": [
        "skin pores",
        "body hair",
        "arm or leg photographs",
        "curved limb perspective",
        "studio tattoo chair background",
    ],
    "on_skin": [
        "flat white paper background",
        "flash sheet layout",
        "mockup frame borders",
        "plastic glossy AI sheen",
        "harsh wet specular glare",
    ],
}

COMMON_NEGATIVE_CONSTRAINTS: list[str] = [
    "copied character or pose from style reference",
    "artist watermarks or handwritten signatures",
    "tattooing studio logos or text captions",
    "muddy low-contrast shading that blurs after healing",
    "overcrowded tangent lines with zero open breathing room",
    "malformed hands, asymmetrical eyes, or garbled props",
]

CONTRADICTORY_TERMS: dict[OutputMode, tuple[tuple[str, str], ...]] = {
    "on_skin": (
        ("flat white paper", "on_skin prompt mentions flat white paper"),
        ("flash sheet", "on_skin prompt mentions flash sheet layout"),
        ("parchment sheet", "on_skin prompt mentions parchment sheet"),
    ),
    "flash_sheet": (
        ("forearm hair", "flash_sheet prompt mentions forearm hair"),
        ("body hair", "flash_sheet prompt mentions body hair"),
        ("skin pores", "flash_sheet prompt mentions skin pores"),
        ("body photograph", "flash_sheet prompt mentions body photograph"),
        ("tattoo photograph on bare skin", "flash_sheet prompt mentions bare skin photograph"),
    ),
}


def _build_reference_assignments(
    subject_refs: list[ReferenceImage],
    style_refs: list[ReferenceImage],
) -> tuple[list[str], list[str], list[str]]:
    subject_tags: list[str] = []
    style_tags: list[str] = []
    lines: list[str] = []
    index = 1

    if subject_refs:
        for ref in subject_refs:
            tag = f"[IMAGE {index}: SUBJECT_REFERENCE]"
            subject_tags.append(tag)
            lines.append(
                f"{tag} ({ref.label}, source: {ref.source}) provides character identity, "
                "facial likeness, silhouette, costume motifs, and iconic props only."
            )
            index += 1
    else:
        tag = f"[IMAGE {index}: SUBJECT_REFERENCE]"
        subject_tags.append(tag)
        lines.append(
            f"{tag} (text-guided character spec) provides character identity, "
            "silhouette, costume motifs, and iconic props only."
        )
        index += 1

    if style_refs:
        for ref in style_refs:
            tag = f"[IMAGE {index}: STYLE_REFERENCE]"
            style_tags.append(tag)
            lines.append(
                f"{tag} ({ref.label}, source: {ref.source}) provides tattooing technique, "
                "line weight, needle shading, color discipline, and contrast handling only."
            )
            index += 1
    else:
        tag = f"[IMAGE {index}: STYLE_REFERENCE]"
        style_tags.append(tag)
        lines.append(
            f"{tag} (style DNA spec) provides tattooing technique, "
            "line weight, needle shading, color discipline, and contrast handling only."
        )

    return subject_tags, style_tags, lines


def compile_prompt(brief: TattooBrief) -> CompiledPrompt:
    """Compile a TattooBrief into multi-provider instructions, Whisk fields, and lint issues."""
    character = brief.character
    universe = brief.universe
    artist = brief.artist
    dna = artist.style_dna

    placement_label, placement_flow = PLACEMENT_GUIDANCE[brief.placement]
    mode_label, mode_directive = MODE_POSITIVE_DIRECTIVES[brief.output_mode]
    subject_tags, style_tags, ref_lines = _build_reference_assignments(
        brief.subject_refs,
        brief.style_refs,
    )

    subject_tag_text = " and ".join(subject_tags)
    style_tag_text = " and ".join(style_tags)

    motifs = "; ".join(character.visual_motifs)
    props = "; ".join(character.iconic_props)
    colors = ", ".join(character.color_cues)

    role_separation = (
        "Strict reference separation: extract only character identity, silhouette, costume "
        f"motifs, and iconic props from {subject_tag_text}. Extract only tattooing technique, "
        f"line weight, needle shading, and palette discipline from {style_tag_text}. "
        "Never copy the subject matter, pose, watermark, signature, or background "
        "from the style reference."
    )

    tattooability = (
        "Tattooability physics: silhouette readable from 2 meters, deliberate negative-space "
        "breathing room to prevent ink spread, clear line-weight hierarchy separating outer "
        "contours from interior details, and durable value contrast engineered for long-term "
        "healed ink longevity."
    )

    style_block = (
        f"Style DNA inspired by {artist.name} ({artist.handle}, {dna.substyle}): "
        f"linework uses {dna.linework}. "
        f"Shading uses {dna.shading}. "
        f"Color palette uses {dna.color_palette}. "
        f"Composition uses {dna.composition}. "
        f"Negative space uses {dna.negative_space}. "
        f"Contrast uses {dna.contrast_notes}. "
        f"Skin flow uses {dna.skin_flow_notes}."
    )

    subject_block = (
        f"Subject: original tattoo design of {character.name} from {universe.name}. "
        f"Visual motifs: {motifs}. Iconic props: {props}. Character color cues: {colors}."
    )

    placement_block = (
        f"Placement and anatomy ({brief.placement}, {placement_label}): {placement_flow}"
    )

    mode_block = f"Output mode ({brief.output_mode}, {mode_label}): {mode_directive}"

    universal_prompt = "\n\n".join(
        [
            "\n".join(ref_lines),
            role_separation,
            subject_block,
            style_block,
            tattooability,
            placement_block,
            mode_block,
        ]
    )

    gemini_instruction = (
        "Use the attached labeled reference images strictly according to their assigned roles.\n\n"
        f"{universal_prompt}\n\n"
        "Render one cohesive, original, tattoo-ready illustration honoring every role constraint."
    )

    flux_instruction = (
        f"Create an original {mode_label} tattoo design of {character.name} ({universe.name}) "
        f"tailored for the {placement_label} ({brief.placement}). "
        f"Take character identity, costume motifs ({motifs}), and props ({props}) solely from "
        f"{subject_tag_text}. Apply only the tattoo linework ({dna.linework}), needle shading "
        f"({dna.shading}), palette discipline ({dna.color_palette}), and contrast "
        f"({dna.contrast_notes}) from {style_tag_text}. Never copy the subject, pose, watermark, "
        f"signature, or background from {style_tag_text}. Maintain 2-meter silhouette readability, "
        f"open negative-space breathing room ({dna.negative_space}), and {dna.skin_flow_notes}. "
        f"{mode_directive}"
    )

    whisk_subject = (
        f"{character.name} from {universe.name}, tattoo centerpiece with motifs: {motifs}; "
        f"iconic props: {props}; palette cues: {colors}. "
        f"Take character likeness only from {subject_tag_text}."
    )
    whisk_scene = (
        f"{mode_label} composition engineered for {placement_label} ({brief.placement}). "
        f"{placement_flow} {mode_directive} {tattooability}"
    )
    whisk_style = (
        f"{dna.substyle} tattoo execution inspired only by technique in {style_tag_text} "
        f"({artist.handle}): {dna.linework}; {dna.shading}; {dna.color_palette}; "
        f"{dna.composition}; {dna.negative_space}; {dna.contrast_notes}. "
        "Never copy any subject, pose, watermark, or signature from the style reference."
    )

    negative_constraints = [
        *MODE_NEGATIVE_CONSTRAINTS[brief.output_mode],
        *COMMON_NEGATIVE_CONSTRAINTS,
    ]

    preliminary = CompiledPrompt(
        universal_prompt=universal_prompt,
        gemini_instruction=gemini_instruction,
        flux_instruction=flux_instruction,
        whisk_subject=whisk_subject,
        whisk_scene=whisk_scene,
        whisk_style=whisk_style,
        negative_constraints=negative_constraints,
        lint_issues=[],
    )
    issues = lint_prompt(preliminary, brief)
    return preliminary.model_copy(update={"lint_issues": issues})


def lint_prompt(compiled: CompiledPrompt, brief: TattooBrief) -> list[PromptLintIssue]:
    """Check compiled prompt fields for role separation, guardrails, and mode contradictions."""
    issues: list[PromptLintIssue] = []
    combined_positive = "\n".join(
        [
            compiled.universal_prompt,
            compiled.gemini_instruction,
            compiled.flux_instruction,
        ]
    )
    lowered = combined_positive.lower()

    if "SUBJECT_REFERENCE" not in combined_positive:
        issues.append(
            PromptLintIssue(
                code="missing_subject_role",
                severity="error",
                message="Prompt does not assign an explicit SUBJECT_REFERENCE image role.",
            )
        )
    if "STYLE_REFERENCE" not in combined_positive:
        issues.append(
            PromptLintIssue(
                code="missing_style_role",
                severity="error",
                message="Prompt does not assign an explicit STYLE_REFERENCE image role.",
            )
        )

    placement_label, _ = PLACEMENT_GUIDANCE[brief.placement]
    if brief.placement.lower() not in lowered and placement_label.lower() not in lowered:
        issues.append(
            PromptLintIssue(
                code="missing_placement",
                severity="warning",
                message=f"Prompt does not mention target placement '{brief.placement}'.",
            )
        )

    mode_expected_cues: dict[OutputMode, tuple[str, ...]] = {
        "flash_sheet": ("flash sheet", "stencil"),
        "on_skin": ("bare skin", "matte tattoo", "healed"),
    }
    if not any(cue in lowered for cue in mode_expected_cues[brief.output_mode]):
        issues.append(
            PromptLintIssue(
                code="mode_alignment_missing",
                severity="warning",
                message=f"Prompt lacks clear rendering cues for output mode '{brief.output_mode}'.",
            )
        )

    has_anti_copy = (
        "never copy" in lowered
        and "watermark" in lowered
        and "signature" in lowered
    )
    if not has_anti_copy:
        issues.append(
            PromptLintIssue(
                code="missing_anti_copy_guardrail",
                severity="error",
                message=(
                    "Prompt lacks explicit guardrail against copying style reference "
                    "subject, watermark, or signature."
                ),
            )
        )

    for field_name in ("whisk_subject", "whisk_scene", "whisk_style"):
        value = getattr(compiled, field_name)
        if not value.strip():
            issues.append(
                PromptLintIssue(
                    code=f"empty_{field_name}",
                    severity="error",
                    message=f"Whisk export field '{field_name}' is empty.",
                )
            )

    for forbidden_term, message in CONTRADICTORY_TERMS[brief.output_mode]:
        if forbidden_term in lowered:
            issues.append(
                PromptLintIssue(
                    code="mode_contradiction",
                    severity="error",
                    message=message,
                )
            )

    return issues
