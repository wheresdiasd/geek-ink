# Multi-reference prompt design

This document explains how `src/geek_ink/prompt_engine.py` turns a `TattooBrief` into structured prompts, why it splits image references by role, and how the linter prevents contradictory instructions.

## Why role separation matters

When you feed two images into an image model with a single vague prompt, the model blends their contents. A tattoo artist style photo starts leaking its original character, pose, studio wall, or Instagram watermark into your new piece.

`compile_prompt` blocks that leak by assigning every attached image a numbered role tag.

- `[IMAGE 1: SUBJECT_REFERENCE]` provides character identity, silhouette, costume motifs, and iconic props.
- `[IMAGE 2: STYLE_REFERENCE]` provides tattooing technique, line weight, needle shading, color discipline, and contrast handling.

When you attach multiple references of the same role, `compile_prompt` numbers them sequentially so each slot stays unambiguous. Every compiled prompt also adds an explicit rule to never copy the subject matter, pose, watermark, signature, or background from the style reference.

## Tattooability physics

An illustration that looks crisp at full screen can blur into a muddy patch on skin after three years. To keep outputs practical for real tattooers, every compiled prompt injects four constraints.

- The silhouette must read clearly from 2 meters.
- Negative space stays open so adjacent lines do not merge as ink settles.
- Outer contours carry heavier line weight than interior detail lines.
- Value contrast separates dark anchors from light skin highlights for healed longevity.

## Anatomical flow and placement

A forearm tattoo and a chest piece do not share the same shape. `PLACEMENT_GUIDANCE` in `src/geek_ink/prompt_engine.py` maps each allowed `Placement` value (`forearm`, `upper_arm_sleeve`, `calf`, `shoulder_blade`, `chest`, and `thigh`) to placement-specific composition rules. For example, `forearm` calls for an elongated vertical axis with margins at the wrist and elbow, while `upper_arm_sleeve` wraps around the deltoid cap.

## Flash sheet vs on-skin modes

The `OutputMode` literal supports two rendering targets that conflict if mixed in one prompt.

- `flash_sheet` renders the design flat on clean white or light parchment paper with even overhead lighting and stencil-ready outer contours. Negative constraints forbid skin pores, body hair, and limb photos.
- `on_skin` renders a matte settled tattoo photographed on clean bare skin conforming to muscle contour. Negative constraints forbid flat white paper backgrounds, mockup borders, and plastic sheen.

Keeping forbidden terms inside `negative_constraints` rather than writing them in the positive prompt avoids confusing diffusion and multimodal models.

## How the prompt linter catches drift

`compile_prompt` passes its draft output through `lint_prompt`, which records `PromptLintIssue` entries for six failure modes.

- Missing `SUBJECT_REFERENCE` or `STYLE_REFERENCE` tags.
- Missing target placement mention.
- Missing rendering cues for the selected `output_mode`.
- Missing anti-copy guardrail words (`never copy`, `watermark`, and `signature`).
- Empty `whisk_subject`, `whisk_scene`, or `whisk_style` fields.
- Contradictory terms inside positive prompt text, such as `flash sheet` inside an `on_skin` prompt or `skin pores` inside a `flash_sheet` prompt.

The HTML gallery renders the lint count on every card so you can spot prompt regressions before spending API credits.

## Whisk export workflow

Every compiled prompt populates three separate fields for Google Whisk.

- `whisk_subject` holds character identity, motifs, props, and color cues.
- `whisk_scene` holds output mode, placement anatomy, and tattooability rules.
- `whisk_style` holds `StyleDNA` technique notes and the anti-copy rule.

The daily runner saves those fields to `runs/<date>/items/<brief_id>/whisk_pack.json` and displays them inside the card's **Whisk pack** toggle.
