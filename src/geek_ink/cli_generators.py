"""Subprocess bridges for local `claude` prompt refinement and `agy` image generation."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

DEFAULT_CLAUDE_BIN = "/home/dev/.local/bin/claude"
DEFAULT_AGY_BIN = "/home/dev/.local/bin/agy"


class CLIGeneratorError(RuntimeError):
    """Raised when the claude or agy CLI generator fails or returns invalid output."""


def _render_contact_sheet(paths: list[Path], out_path: Path, title_prefix: str) -> Path:
    cols = min(len(paths), 3)
    rows = (len(paths) + cols - 1) // cols
    cell_w, cell_h = 420, 520
    pad, label_h = 12, 32
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)
    for idx, img_path in enumerate(paths):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        with Image.open(img_path) as raw:
            rgb = raw.convert("RGB")
            rgb.thumbnail((cell_w - pad * 2, cell_h - label_h - pad))
            paste_x = x0 + (cell_w - rgb.width) // 2
            paste_y = y0 + label_h + (cell_h - label_h - rgb.height) // 2
            sheet.paste(rgb, (paste_x, paste_y))
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + label_h - 4), fill=(30, 36, 48))
        draw.text(
            (x0 + 10, y0 + 8),
            f"{title_prefix} {idx + 1}: {img_path.name}",
            fill=(240, 244, 248),
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path.resolve()


def build_reference_sheets(
    subject_paths: list[Path],
    style_paths: list[Path],
    sheet_dir: Path,
) -> tuple[Path | None, Path | None]:
    """Composite multiple subject/style refs into at most 2 sheets (stays <= 3 image inputs)."""
    valid_subjects = [p.resolve() for p in subject_paths if p.is_file()]
    valid_styles = [p.resolve() for p in style_paths if p.is_file()]

    subject_sheet: Path | None = None
    if len(valid_subjects) == 1:
        subject_sheet = valid_subjects[0]
    elif len(valid_subjects) > 1:
        subject_sheet = _render_contact_sheet(
            valid_subjects[:5], sheet_dir / "subject_sheet.png", "SUBJECT"
        )

    style_sheet: Path | None = None
    if len(valid_styles) == 1:
        style_sheet = valid_styles[0]
    elif len(valid_styles) > 1:
        style_sheet = _render_contact_sheet(
            valid_styles[:3], sheet_dir / "style_sheet.png", "STYLE"
        )

    return subject_sheet, style_sheet


def _format_sheet_refs(subject_sheet: Path | None, style_sheet: Path | None) -> str:
    lines: list[str] = []
    idx = 1
    if subject_sheet is not None:
        lines.append(
            f"[IMAGE {idx}: SUBJECT_REFERENCE_SHEET] {subject_sheet} "
            "(selected character refs; use for identity, mask, motifs, and costume only)"
        )
        idx += 1
    if style_sheet is not None:
        lines.append(
            f"[IMAGE {idx}: STYLE_REFERENCE_SHEET] {style_sheet} "
            "(selected tattoo works; use for technique, line weight, shading, and contrast only)"
        )
    return "\n".join(lines) if lines else "(no local reference sheets provided)"


def _validate_generated_png(
    resolved_output: Path,
    stderr: str,
    stdout: str,
    tool_label: str,
) -> Path:
    if not resolved_output.is_file() or resolved_output.stat().st_size == 0:
        excerpt = _output_excerpt(stderr, stdout)
        raise CLIGeneratorError(
            f"{tool_label} did not write a non-empty image to {resolved_output}: {excerpt}"
        )

    try:
        with Image.open(resolved_output) as img:
            img.verify()
    except (OSError, SyntaxError, ValueError) as exc:
        excerpt = _output_excerpt(stderr, stdout)
        raise CLIGeneratorError(
            f"{tool_label} wrote an invalid image at {resolved_output}: {exc} ({excerpt})"
        ) from exc

    return resolved_output


def _build_add_dir_args(paths: list[Path]) -> list[str]:
    seen: set[str] = set()
    args: list[str] = []
    for path in paths:
        parent = str(path.resolve().parent)
        if parent not in seen:
            seen.add(parent)
            args.extend(["--add-dir", parent])
    return args


def _format_labeled_paths(subject_paths: list[Path], style_paths: list[Path]) -> str:
    lines: list[str] = []
    idx = 1
    for path in subject_paths:
        lines.append(f"[IMAGE {idx}: SUBJECT_REFERENCE] {path.resolve()}")
        idx += 1
    for path in style_paths:
        lines.append(f"[IMAGE {idx}: STYLE_REFERENCE] {path.resolve()}")
        idx += 1
    return "\n".join(lines) if lines else "(no local reference files provided)"


def _output_excerpt(stderr: str, stdout: str, limit: int = 600) -> str:
    parts: list[str] = []
    err_clean = stderr.strip()
    out_clean = stdout.strip()
    if err_clean:
        parts.append(f"stderr: {err_clean[:limit]}")
    if out_clean:
        parts.append(f"stdout: {out_clean[:limit]}")
    return " | ".join(parts) if parts else "no output captured"


def refine_prompt_with_claude_cli(
    prompt: str,
    subject_paths: list[Path],
    style_paths: list[Path],
    claude_bin: str = DEFAULT_CLAUDE_BIN,
    timeout_seconds: int = 180,
) -> str:
    """Ask Claude CLI to inspect all reference images and return one refined image prompt."""
    labeled_refs = _format_labeled_paths(subject_paths, style_paths)
    add_dir_args = _build_add_dir_args([*subject_paths, *style_paths])
    instruction = (
        "Use the Read tool to visually inspect every reference image listed below.\n"
        f"There are {len(subject_paths)} selected character reference image(s) "
        f"and {len(style_paths)} selected artist tattoo work reference image(s).\n\n"
        f"{labeled_refs}\n\n"
        "Critique the pose, silhouette, angle, expression, and composition diversity across "
        "the character references, and analyze line weight, needle shading, halftone grit, "
        "contrast, and layout adaptability across the artist tattoo work references.\n"
        "Synthesize ONE sharp, copy-ready image generation prompt that:\n"
        "- preserves character identity, motifs, and iconic props while inventing a fresh "
        "dynamic pose, angle, and expression (never copying one static frame),\n"
        "- adapts ONLY the tattooing technique from the style references (never copying "
        "subject matter, pose, watermark, signature, or arm photo),\n"
        "- honors the exact placement, anatomy flow, tattooability physics, and output mode "
        "specified in the base compiled prompt below.\n\n"
        "Base compiled prompt:\n"
        f"{prompt}\n\n"
        "Return ONLY the final copy-ready image generation prompt text with no preamble, "
        "no critique essay, and no markdown code fences."
    )

    argv = [claude_bin, "-p", instruction, "--allowedTools", "Read", *add_dir_args]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CLIGeneratorError(
            f"Claude CLI timed out after {timeout_seconds}s."
        ) from exc
    except OSError as exc:
        raise CLIGeneratorError(
            f"Failed to invoke Claude CLI '{claude_bin}': {exc}"
        ) from exc

    if completed.returncode != 0:
        excerpt = _output_excerpt(completed.stderr, completed.stdout)
        raise CLIGeneratorError(
            f"Claude CLI exited with status {completed.returncode}: {excerpt}"
        )

    refined = completed.stdout.strip()
    if not refined:
        excerpt = _output_excerpt(completed.stderr, completed.stdout)
        raise CLIGeneratorError(f"Claude CLI returned empty stdout ({excerpt}).")
    return refined


def generate_image_with_agy_cli(
    prompt: str,
    subject_paths: list[Path],
    style_paths: list[Path],
    output_path: Path,
    agy_bin: str = DEFAULT_AGY_BIN,
    timeout_seconds: int = 300,
) -> Path:
    """Ask agy CLI to synthesize a PNG from <= 2 composited reference sheets."""
    resolved_output = output_path.resolve()
    resolved_output.parent.mkdir(parents=True, exist_ok=True)
    # Remove any prior file so a failed invocation can never pass with stale pixels.
    resolved_output.unlink(missing_ok=True)

    subject_sheet, style_sheet = build_reference_sheets(
        subject_paths, style_paths, resolved_output.parent
    )
    sheet_paths = [p for p in (subject_sheet, style_sheet) if p is not None]
    labeled_refs = _format_sheet_refs(subject_sheet, style_sheet)
    add_dir_args = _build_add_dir_args([resolved_output, *sheet_paths])
    instruction = (
        "Generate ONE raster tattoo image synthesizing the reference sheet(s) below "
        "according to the prompt (<= 2 sheets to stay within ImagePaths maxItems=3).\n\n"
        f"{labeled_refs}\n\n"
        "Image generation prompt:\n"
        f"{prompt}\n\n"
        f"Save the final generated PNG image at this exact absolute path:\n{resolved_output}\n"
        "Reply with the exact saved file path only."
    )

    argv = [
        agy_bin,
        "-p",
        instruction,
        "--dangerously-skip-permissions",
        "--print-timeout",
        f"{timeout_seconds}s",
        *add_dir_args,
    ]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CLIGeneratorError(
            f"agy CLI timed out after {timeout_seconds}s."
        ) from exc
    except OSError as exc:
        raise CLIGeneratorError(
            f"Failed to invoke agy CLI '{agy_bin}': {exc}"
        ) from exc

    if completed.returncode != 0:
        excerpt = _output_excerpt(completed.stderr, completed.stdout)
        raise CLIGeneratorError(
            f"agy CLI exited with status {completed.returncode}: {excerpt}"
        )

    return _validate_generated_png(
        resolved_output, completed.stderr, completed.stdout, "agy CLI"
    )


def generate_image_with_claude_cli(
    prompt: str,
    subject_paths: list[Path],
    style_paths: list[Path],
    output_path: Path,
    claude_bin: str = DEFAULT_CLAUDE_BIN,
    timeout_seconds: int = 300,
) -> Path:
    """Ask Claude CLI to generate a real PNG via connected MCP/image tools (no fake Pillow art)."""
    resolved_output = output_path.resolve()
    resolved_output.parent.mkdir(parents=True, exist_ok=True)
    resolved_output.unlink(missing_ok=True)

    subject_sheet, style_sheet = build_reference_sheets(
        subject_paths, style_paths, resolved_output.parent
    )
    sheet_paths = [p for p in (subject_sheet, style_sheet) if p is not None]
    labeled_refs = _format_sheet_refs(subject_sheet, style_sheet)
    add_dir_args = _build_add_dir_args([resolved_output, *sheet_paths])
    instruction = (
        "Inspect the reference sheet(s) below and use a connected raster image or design "
        "generation MCP tool (for example Canva MCP generate/export if available) to create "
        "ONE real, high-quality tattoo flash artwork matching the prompt.\n"
        "Strictly forbid crude programmatic placeholder shapes (do NOT draw fake rectangles, "
        "circles, or stick figures with Pillow/SVG/matplotlib). If no real image-generation "
        "tool is available or generation fails, do NOT create a placeholder file; reply with "
        "the exact reason instead.\n\n"
        f"{labeled_refs}\n\n"
        "Image generation prompt:\n"
        f"{prompt}\n\n"
        f"Export/save the final generated PNG image to:\n{resolved_output}\n"
        "Reply with the saved file path or the exact error."
    )

    argv = [
        claude_bin,
        "-p",
        instruction,
        "--dangerously-skip-permissions",
        *add_dir_args,
    ]
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CLIGeneratorError(
            f"Claude CLI timed out after {timeout_seconds}s."
        ) from exc
    except OSError as exc:
        raise CLIGeneratorError(
            f"Failed to invoke Claude CLI '{claude_bin}': {exc}"
        ) from exc

    if completed.returncode != 0:
        excerpt = _output_excerpt(completed.stderr, completed.stdout)
        raise CLIGeneratorError(
            f"Claude CLI exited with status {completed.returncode}: {excerpt}"
        )

    return _validate_generated_png(
        resolved_output, completed.stderr, completed.stdout, "Claude CLI"
    )
