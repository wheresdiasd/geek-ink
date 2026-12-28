"""Standalone dark-mode HTML visual report builder for tattoo execution runs."""

from __future__ import annotations

import base64
import html
import io
import mimetypes
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from geek_ink.domain import (
    ArtistMatch,
    ExecutionPlan,
    SelectedArtistWork,
    SelectedCharacterImage,
)

REPORT_CSS = """
:root {
  --bg: #0a0c10;
  --surface: #12161f;
  --surface-alt: #181e2a;
  --border: #263044;
  --text: #edf2f8;
  --muted: #93a1ba;
  --accent: #4ecdc4;
  --accent-warm: #f59e0b;
  --danger: #f25f5c;
  --ok: #5bd68a;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 2rem;
  font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: radial-gradient(circle at top right, #141c2b 0%, var(--bg) 50%);
  color: var(--text);
  line-height: 1.5;
}
.container {
  max-width: 1440px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.hero {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 1.5rem 1.75rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.hero h1 { margin: 0; font-size: 1.85rem; letter-spacing: 0.01em; }
.idea-quote {
  margin: 0;
  padding: 0.85rem 1rem;
  background: var(--surface-alt);
  border-left: 3px solid var(--accent);
  border-radius: 6px;
  font-size: 1.05rem;
}
.section {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 1.4rem 1.6rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  border-bottom: 1px solid var(--border);
  padding-bottom: 0.75rem;
}
.section-head h2 { margin: 0; font-size: 1.25rem; }
.stage-tag {
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  padding: 0.2rem 0.6rem;
  border-radius: 999px;
  background: #1a2834;
  border: 1px solid var(--accent);
  color: var(--accent);
  margin-right: 0.6rem;
}
.meta { color: var(--muted); font-size: 0.9rem; }
.badges { display: flex; flex-wrap: wrap; gap: 0.45rem; }
.badge {
  font-size: 0.76rem;
  padding: 0.2rem 0.55rem;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  color: var(--text);
}
.badge.pinned { border-color: var(--accent-warm); color: var(--accent-warm); font-weight: 700; }
.badge.auto { border-color: var(--ok); color: var(--ok); font-weight: 700; }
.badge.danger { border-color: var(--danger); color: var(--danger); }
.badge.accent { border-color: var(--accent); color: var(--accent); }
.two-col {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 1.25rem;
}
.signal-list { display: flex; flex-direction: column; gap: 0.65rem; }
.signal-row {
  display: grid;
  grid-template-columns: 145px 1fr 56px;
  align-items: center;
  gap: 0.75rem;
  font-size: 0.88rem;
}
.bar-track {
  height: 10px;
  background: #0c1018;
  border: 1px solid var(--border);
  border-radius: 999px;
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  background: linear-gradient(90deg, #2ca6a4, var(--accent));
  border-radius: 999px;
}
table.data-table { width: 100%; border-collapse: collapse; font-size: 0.86rem; }
table.data-table th, table.data-table td {
  padding: 0.55rem 0.65rem;
  border-top: 1px solid var(--border);
  text-align: left;
}
table.data-table th { color: var(--muted); font-weight: 600; background: var(--surface-alt); }
tr.active-row { background: rgba(78, 205, 196, 0.08); }
.card-grid-5 {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(245px, 1fr));
  gap: 1rem;
}
.card-grid-3 {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 1rem;
}
.ref-card {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.ref-card img {
  width: 100%;
  height: 220px;
  object-fit: cover;
  display: block;
  background: #07090d;
}
.placeholder {
  height: 160px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
  text-align: center;
  color: var(--muted);
  background: #07090d;
  border-bottom: 1px solid var(--border);
  font-size: 0.84rem;
}
.ref-body {
  padding: 0.9rem;
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
  font-size: 0.84rem;
}
.ref-body h3 { margin: 0; font-size: 0.96rem; }
.score-strip {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 0.35rem;
  font-size: 0.78rem;
  color: var(--muted);
}
.score-strip strong { color: var(--text); }
.rejected-panel {
  background: rgba(242, 95, 92, 0.08);
  border: 1px solid rgba(242, 95, 92, 0.5);
  border-radius: 10px;
  padding: 0.9rem 1.1rem;
}
.rejected-panel h3 { margin: 0 0 0.45rem; font-size: 0.95rem; color: var(--danger); }
.heatmap-wrap { overflow-x: auto; }
table.heatmap { border-collapse: collapse; font-size: 0.76rem; }
table.heatmap th, table.heatmap td {
  padding: 0.4rem 0.55rem;
  border: 1px solid var(--border);
  text-align: center;
  white-space: nowrap;
}
table.heatmap th { background: var(--surface-alt); color: var(--muted); font-weight: 600; }
table.heatmap th.rej-label { color: var(--danger); }
.final-layout {
  display: grid;
  grid-template-columns: minmax(280px, 520px) 1fr;
  gap: 1.5rem;
  align-items: start;
}
.final-image img {
  width: 100%;
  height: auto;
  display: block;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: #07090d;
}
.brief-box {
  background: var(--surface-alt);
  border: 1px solid var(--accent-warm);
  border-radius: 10px;
  padding: 1rem;
}
.brief-box h3 { margin: 0 0 0.5rem; font-size: 0.95rem; color: var(--accent-warm); }
details {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.7rem 0.9rem;
}
summary { cursor: pointer; font-weight: 600; font-size: 0.9rem; color: var(--accent); }
pre {
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.8rem;
  margin: 0.65rem 0 0;
  color: var(--text);
}
@media (max-width: 900px) {
  body { padding: 1rem; }
  .final-layout { grid-template-columns: 1fr; }
}
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _embed_image_data_uri(
    image_path: str | Path | None,
    *,
    max_edge: int | None = None,
    jpeg_quality: int = 88,
) -> str | None:
    if not image_path:
        return None
    target = Path(image_path)
    if not target.is_file():
        return None
    try:
        with Image.open(target) as src:
            img = ImageOps.exif_transpose(src)
            if max_edge is not None and max(img.size) > max_edge:
                img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            is_png = target.suffix.lower() == ".png" or img.mode in {"RGBA", "LA", "P"}
            buffer = io.BytesIO()
            if is_png:
                img.save(buffer, format="PNG", optimize=True)
                mime = "image/png"
            else:
                img.convert("RGB").save(
                    buffer,
                    format="JPEG",
                    quality=jpeg_quality,
                    optimize=True,
                )
                mime = "image/jpeg"
            raw = buffer.getvalue()
    except (UnidentifiedImageError, OSError):
        raw = target.read_bytes()
        guessed, _ = mimetypes.guess_type(target.name)
        mime = guessed if guessed and guessed.startswith("image/") else "image/png"
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    ordered = candidates if bold else (candidates[1], candidates[0])
    for font_path in ordered:
        if Path(font_path).is_file():
            try:
                return ImageFont.truetype(font_path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _paste_contained(
    canvas: Image.Image,
    image_path: str | Path | None,
    box: tuple[int, int, int, int],
    *,
    bg_color: tuple[int, int, int] = (7, 9, 13),
) -> tuple[int, int] | None:
    x0, y0, x1, y1 = box
    box_w = x1 - x0
    box_h = y1 - y0
    draw = ImageDraw.Draw(canvas)
    draw.rectangle(box, fill=bg_color)
    if not image_path:
        return None
    target = Path(image_path)
    if not target.is_file():
        return None
    try:
        with Image.open(target) as src:
            original_size = src.size
            oriented = ImageOps.exif_transpose(src).convert("RGB")
            fitted = ImageOps.contain(oriented, (box_w, box_h), Image.Resampling.LANCZOS)
            paste_x = x0 + (box_w - fitted.width) // 2
            paste_y = y0 + (box_h - fitted.height) // 2
            canvas.paste(fitted, (paste_x, paste_y))
            return original_size
    except (UnidentifiedImageError, OSError):
        return None


def _draw_badge(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    *,
    fg: tuple[int, int, int],
    bg: tuple[int, int, int],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x = 8
    pad_y = 4
    draw.rounded_rectangle(
        (x, y, x + tw + pad_x * 2, y + th + pad_y * 2),
        radius=5,
        fill=bg,
        outline=fg,
        width=1,
    )
    draw.text((x + pad_x, y + pad_y - bbox[1]), text, fill=fg, font=font)


def build_comparison_sheet(
    plan: ExecutionPlan,
    output_dir: Path,
    generator: str,
    model: str,
    output_image_name: str = "output.png",
    comparison_image_name: str = "comparison.png",
    generation_error: str | None = None,
) -> Path:
    """Render an 1800x1120 side-by-side input references vs generated output PNG board."""
    output_dir.mkdir(parents=True, exist_ok=True)
    canvas_w, canvas_h = 1800, 1120
    bg = (11, 14, 20)
    surface = (18, 22, 31)
    border = (42, 52, 72)
    text_fg = (237, 242, 248)
    muted_fg = (147, 161, 186)
    teal = (78, 205, 196)
    amber = (245, 158, 11)
    green = (91, 214, 138)
    danger = (242, 95, 92)

    canvas = Image.new("RGB", (canvas_w, canvas_h), bg)
    draw = ImageDraw.Draw(canvas)

    title_font = _load_font(26, bold=True)
    sub_font = _load_font(16, bold=False)
    head_font = _load_font(16, bold=True)
    card_title_font = _load_font(14, bold=True)
    card_meta_font = _load_font(12, bold=False)
    badge_font = _load_font(11, bold=True)
    msg_font = _load_font(18, bold=False)

    # Top header bar.
    draw.rectangle((0, 0, canvas_w, 92), fill=(15, 19, 28))
    draw.line((0, 92, canvas_w, 92), fill=border, width=2)
    title_text = (
        f"{plan.character_match.character.name}  x  "
        f"{plan.artist_selection.selected.artist.name}   "
        f"({generator} / {model})"
    )
    draw.text((26, 16), title_text, fill=text_fg, font=title_font)
    prompt_line = textwrap.shorten(plan.idea.prompt, width=150, placeholder="...")
    draw.text((26, 54), prompt_line, fill=muted_fg, font=sub_font)

    # Left panel: Row 1 — Character references (up to 5).
    char_items = plan.selected_character_images[:5]
    draw.text(
        (24, 108),
        f"INPUTS: CHARACTER REFERENCES ({len(plan.selected_character_images)} selected)",
        fill=teal,
        font=head_font,
    )
    left_x = 24
    left_w = 1056
    char_gap = 14
    char_card_w = (left_w - char_gap * 4) // 5
    char_y = 138
    char_card_h = 402
    for idx, item in enumerate(char_items):
        cx = left_x + idx * (char_card_w + char_gap)
        is_anchor = idx == 0
        card_outline = teal if is_anchor else border
        outline_w = 3 if is_anchor else 1
        draw.rounded_rectangle(
            (cx, char_y, cx + char_card_w, char_y + char_card_h),
            radius=10,
            fill=surface,
            outline=card_outline,
            width=outline_w,
        )
        if is_anchor:
            badge_label = "#1 CONTROLNET" if generator == "modal" else "#1 ANCHOR"
            _draw_badge(draw, cx + 8, char_y + 8, badge_label, fg=teal, bg=(18, 36, 40),
                        font=badge_font)
        else:
            _draw_badge(
                draw,
                cx + 8,
                char_y + 8,
                f"#{item.selection_rank} DIVERSE",
                fg=muted_fg,
                bg=(24, 30, 42),
                font=badge_font,
            )

        img_box = (cx + 8, char_y + 38, cx + char_card_w - 8, char_y + 324)
        loaded_size = _paste_contained(canvas, item.candidate.image_path, img_box)
        if loaded_size is None:
            draw.text((cx + 16, char_y + 165), "missing image", fill=muted_fg, font=card_meta_font)

        draw.text(
            (cx + 10, char_y + 334),
            textwrap.shorten(item.candidate.image_id, width=22, placeholder="..."),
            fill=text_fg,
            font=card_title_font,
        )
        pose_text = textwrap.shorten(item.candidate.pose_tag or "-", width=25, placeholder="...")
        angle_text = textwrap.shorten(item.candidate.angle_tag or "-", width=25, placeholder="...")
        draw.text((cx + 10, char_y + 356), pose_text, fill=muted_fg, font=card_meta_font)
        draw.text((cx + 10, char_y + 375), angle_text, fill=muted_fg, font=card_meta_font)

    # Left panel: Row 2 — Artist style references (up to 3).
    work_items = plan.selected_artist_works[:3]
    draw.text(
        (24, 566),
        f"INPUTS: ARTIST STYLE REFERENCES ({len(plan.selected_artist_works)} selected)",
        fill=amber,
        font=head_font,
    )
    work_gap = 18
    work_card_w = (left_w - work_gap * 2) // 3
    work_y = 596
    work_card_h = 496
    for idx, work_item in enumerate(work_items):
        wx = left_x + idx * (work_card_w + work_gap)
        draw.rounded_rectangle(
            (wx, work_y, wx + work_card_w, work_y + work_card_h),
            radius=10,
            fill=surface,
            outline=amber,
            width=2,
        )
        style_badge = "IP-ADAPTER STYLE" if generator == "modal" else "STYLE REF"
        _draw_badge(draw, wx + 10, work_y + 10, style_badge, fg=amber, bg=(40, 29, 14),
                    font=badge_font)

        img_box = (wx + 10, work_y + 40, wx + work_card_w - 10, work_y + 416)
        loaded_size = _paste_contained(canvas, work_item.work.image_path, img_box)
        if loaded_size is None:
            draw.text((wx + 24, work_y + 215), "no local image", fill=muted_fg, font=card_meta_font)

        draw.text(
            (wx + 12, work_y + 426),
            textwrap.shorten(work_item.work.work_id, width=30, placeholder="..."),
            fill=text_fg,
            font=card_title_font,
        )
        draw.text(
            (wx + 12, work_y + 448),
            textwrap.shorten(work_item.work.title, width=40, placeholder="..."),
            fill=muted_fg,
            font=card_meta_font,
        )
        draw.text(
            (wx + 12, work_y + 469),
            work_item.work.composition_type,
            fill=amber,
            font=card_meta_font,
        )

    # Right panel: Generated Output.
    out_x0, out_y0, out_x1, out_y1 = 1104, 138, 1776, 1092
    draw.text((out_x0, 108), "GENERATED OUTPUT", fill=green, font=head_font)
    draw.rounded_rectangle(
        (out_x0, out_y0, out_x1, out_y1),
        radius=12,
        fill=surface,
        outline=green,
        width=2,
    )
    out_path = output_dir / output_image_name
    out_box = (out_x0 + 14, out_y0 + 14, out_x1 - 14, out_y1 - 46)
    out_size = _paste_contained(canvas, out_path, out_box)
    if out_size is not None:
        footer_text = f"{output_image_name}  |  {out_size[0]}x{out_size[1]}  |  {model}"
        draw.text(
            (out_x0 + 16, out_y1 - 30),
            textwrap.shorten(footer_text, width=72, placeholder="..."),
            fill=muted_fg,
            font=card_meta_font,
        )
    elif generation_error is not None and generation_error.strip():
        err_lines = textwrap.wrap(generation_error.strip(), width=46)[:10]
        err_y = out_y0 + 120
        draw.text((out_x0 + 36, err_y), "GENERATION ERROR", fill=danger, font=head_font)
        err_y += 36
        for line in err_lines:
            draw.text((out_x0 + 36, err_y), line, fill=text_fg, font=msg_font)
            err_y += 28
    else:
        draw.text(
            (out_x0 + 36, out_y0 + 420),
            f"Missing output: {output_image_name}",
            fill=muted_fg,
            font=msg_font,
        )

    comparison_path = output_dir / comparison_image_name
    tmp_path = comparison_path.with_suffix(".tmp.png")
    canvas.save(tmp_path, format="PNG")
    tmp_path.replace(comparison_path)
    return comparison_path


def _safe_http_url(url: str) -> str | None:
    cleaned = url.strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return None


def _bar_row(label: str, score: float) -> str:
    pct = max(0.0, min(100.0, score * 100.0))
    return (
        '<div class="signal-row">'
        f"<span>{_esc(label)}</span>"
        f'<div class="bar-track"><div class="bar-fill" style="width: {pct:.1f}%"></div></div>'
        f"<strong>{score:.2f}</strong>"
        "</div>"
    )


def _render_artist_row(match: ArtistMatch, rank: int, active_id: str) -> str:
    b = match.breakdown
    row_cls = ' class="active-row"' if match.artist.id == active_id else ""
    active_tag = (
        ' <span class="badge accent">selected</span>' if match.artist.id == active_id else ""
    )
    return (
        f"<tr{row_cls}>"
        f"<td>#{rank}</td>"
        f"<td><strong>{_esc(match.artist.name)}</strong> "
        f'<span class="meta">({_esc(match.artist.handle)})</span>{active_tag}</td>'
        f"<td>{b.style_mood_score:.2f}</td>"
        f"<td>{b.universe_affinity_score:.2f}</td>"
        f"<td>{b.placement_scale_score:.2f}</td>"
        f"<td>{b.color_mode_score:.2f}</td>"
        f"<td><strong>{b.total_score:.4f}</strong></td>"
        "</tr>"
    )


def _render_character_card(item: SelectedCharacterImage, generator: str) -> str:
    cand = item.candidate
    src_uri = _embed_image_data_uri(cand.image_path, max_edge=720)
    if src_uri is not None:
        media = f'<img src="{_esc(src_uri)}" alt="{_esc(cand.image_id)} reference">'
    else:
        media = f'<div class="placeholder">Missing image: {_esc(cand.image_id)}</div>'

    tag_badges: list[str] = [f'<span class="badge accent">#{item.selection_rank}</span>']
    if generator == "modal" and item.selection_rank == 1:
        tag_badges.append('<span class="badge accent">CONTROLNET POSE</span>')
    if cand.pose_tag:
        tag_badges.append(f'<span class="badge">pose: {_esc(cand.pose_tag)}</span>')
    if cand.angle_tag:
        tag_badges.append(f'<span class="badge">angle: {_esc(cand.angle_tag)}</span>')
    if cand.expression_tag:
        tag_badges.append(f'<span class="badge">expr: {_esc(cand.expression_tag)}</span>')
    tag_badges.append(f'<span class="badge">comp: {_esc(cand.composition_type)}</span>')

    caption_html = f'<div class="meta">{_esc(cand.caption)}</div>' if cand.caption else ""
    return (
        '<article class="ref-card">'
        f"{media}"
        '<div class="ref-body">'
        f"<h3>{_esc(cand.image_id)}</h3>"
        f'<div class="badges">{"".join(tag_badges)}</div>'
        '<div class="score-strip">'
        f"<span>rel: <strong>{item.relevance_score:.3f}</strong></span>"
        f"<span>div: <strong>{item.diversity_score:.3f}</strong></span>"
        f"<span>MMR: <strong>{item.mmr_score:.4f}</strong></span>"
        f"<span>max_sim: <strong>{item.max_similarity_to_selected:.4f}</strong></span>"
        "</div>"
        f"{caption_html}"
        f'<div class="meta">{_esc(item.rationale)}</div>'
        "</div>"
        "</article>"
    )


def _heat_color(value: float) -> str:
    clamped = max(0.0, min(1.0, value))
    if clamped >= 0.85:
        alpha = 0.35 + (clamped - 0.85) * 3.0
        return f"rgba(242, 95, 92, {min(0.85, alpha):.2f})"
    if clamped >= 0.6:
        alpha = 0.18 + (clamped - 0.6) * 1.4
        return f"rgba(245, 158, 11, {min(0.55, alpha):.2f})"
    alpha = 0.08 + clamped * 0.45
    return f"rgba(78, 205, 196, {min(0.35, alpha):.2f})"


def _render_heatmap(plan: ExecutionPlan) -> str:
    matrix = plan.character_similarity_matrix
    if not matrix:
        return '<div class="meta">No similarity matrix computed.</div>'

    selected_ids = [item.candidate.image_id for item in plan.selected_character_images]
    selected_set = set(selected_ids)
    rejected_ids = [rid for rid in plan.rejected_near_duplicates if rid not in selected_set]
    ordered_ids = [
        cid for cid in [*selected_ids, *rejected_ids] if cid in matrix
    ]
    if not ordered_ids:
        return '<div class="meta">No similarity entries available for selected candidates.</div>'

    header_cells = "".join(
        f'<th class="{"rej-label" if cid not in selected_set else ""}" '
        f'title="{_esc(cid)}">{_esc(cid)}</th>'
        for cid in ordered_ids
    )
    body_rows: list[str] = []
    for row_id in ordered_ids:
        row_cls = "rej-label" if row_id not in selected_set else ""
        cells: list[str] = []
        for col_id in ordered_ids:
            val = matrix.get(row_id, {}).get(col_id, 0.0)
            bg = "#1b2434" if row_id == col_id else _heat_color(val)
            cells.append(
                f'<td style="background: {bg}" '
                f'title="{_esc(row_id)} vs {_esc(col_id)}: {val:.4f}">{val:.2f}</td>'
            )
        body_rows.append(
            f'<tr><th class="{row_cls}" title="{_esc(row_id)}">{_esc(row_id)}</th>'
            f'{"".join(cells)}</tr>'
        )
    return (
        '<div class="heatmap-wrap">'
        '<table class="heatmap">'
        f"<thead><tr><th>Candidate</th>{header_cells}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table>"
        "</div>"
    )


def _render_rejected_panel(plan: ExecutionPlan) -> str:
    if not plan.rejected_near_duplicates:
        return (
            '<div class="rejected-panel" style="border-color: var(--border); '
            'background: var(--surface-alt);">'
            '<h3 style="color: var(--muted);">Rejected Near-Duplicates (0)</h3>'
            '<div class="meta">No candidate exceeded the near-duplicate similarity threshold.</div>'
            "</div>"
        )

    selected_ids = [item.candidate.image_id for item in plan.selected_character_images]
    items_html: list[str] = []
    for rid in plan.rejected_near_duplicates:
        row = plan.character_similarity_matrix.get(rid, {})
        max_sim = max((row.get(sid, 0.0) for sid in selected_ids), default=0.0)
        items_html.append(
            f'<span class="badge danger">{_esc(rid)} (max_sim={max_sim:.3f})</span>'
        )
    return (
        '<div class="rejected-panel">'
        f"<h3>Rejected Near-Duplicates ({len(plan.rejected_near_duplicates)})</h3>"
        f'<div class="badges">{"".join(items_html)}</div>'
        "</div>"
    )


def _render_work_card(item: SelectedArtistWork, generator: str) -> str:
    work = item.work
    src_uri = _embed_image_data_uri(work.image_path, max_edge=720)
    if src_uri is not None:
        media = f'<img src="{_esc(src_uri)}" alt="{_esc(work.title)}">'
    else:
        media = f'<div class="placeholder">No local image attached ({_esc(work.work_id)})</div>'

    role_badge = (
        '<span class="badge pinned">IP-ADAPTER STYLE</span>'
        if generator == "modal"
        else ""
    )
    tech_badges = "".join(
        f'<span class="badge">{_esc(tag)}</span>' for tag in work.tattoo_technique_tags
    )
    paired_badges = "".join(
        f'<span class="badge accent">{_esc(cid)}</span>' for cid in item.paired_character_image_ids
    )
    paired_html = paired_badges or '<span class="meta">none</span>'
    notes_html = f'<div class="meta">{_esc(work.notes)}</div>' if work.notes else ""
    return (
        '<article class="ref-card">'
        f"{media}"
        '<div class="ref-body">'
        f"<h3>{_esc(work.title)}</h3>"
        f'<div class="meta">{_esc(work.work_id)} · artist: {_esc(work.artist_id)}</div>'
        '<div class="badges">'
        f"{role_badge}"
        f'<span class="badge accent">{_esc(work.composition_type)}</span>'
        f'<span class="badge">{_esc(work.palette_mode)}</span>'
        f'<span class="badge">{_esc(work.placement)}</span>'
        "</div>"
        f'<div class="badges">{tech_badges}</div>'
        '<div class="meta">Paired character refs:</div>'
        f'<div class="badges">{paired_html}</div>'
        '<div class="score-strip">'
        f"<span>artist: <strong>{item.artist_match_score:.2f}</strong></span>"
        f"<span>universe/char: <strong>{item.universe_character_score:.2f}</strong></span>"
        f"<span>adaptation: <strong>{item.adaptation_score:.4f}</strong></span>"
        f"<span>total: <strong>{item.total_score:.4f}</strong></span>"
        "</div>"
        f'<div class="meta">{_esc(item.rationale)}</div>'
        f"{notes_html}"
        "</div>"
        "</article>"
    )


def build_execution_report(
    plan: ExecutionPlan,
    output_dir: Path,
    generator: str,
    model: str,
    output_image_name: str = "output.png",
    refined_brief_text: str | None = None,
    generation_error: str | None = None,
) -> Path:
    """Write a standalone dark-mode HTML execution report into output_dir/report.html."""
    output_dir.mkdir(parents=True, exist_ok=True)
    char_match = plan.character_match
    artist_sel = plan.artist_selection
    selected_artist = artist_sel.selected
    artist = selected_artist.artist
    breakdown = selected_artist.breakdown

    mode_badge = (
        '<span class="badge pinned">PINNED</span>'
        if artist_sel.pinned
        else '<span class="badge auto">AUTO-SELECTED</span>'
    )
    ig_url = _safe_http_url(artist.instagram_url)
    ig_html = (
        f'<a href="{_esc(ig_url)}" target="_blank" rel="noopener noreferrer">'
        f"{_esc(artist.handle)}</a>"
        if ig_url is not None
        else _esc(artist.handle)
    )

    matched_terms_html = "".join(
        f'<span class="badge">{_esc(term)}</span>' for term in char_match.matched_terms
    )
    artist_signals_html = "".join(
        f'<span class="badge">{_esc(sig)}</span>' for sig in selected_artist.matched_signals
    )
    suggestions_rows = "".join(
        _render_artist_row(match, idx, artist.id)
        for idx, match in enumerate(artist_sel.suggestions, start=1)
    )

    comparison_path = build_comparison_sheet(
        plan=plan,
        output_dir=output_dir,
        generator=generator,
        model=model,
        output_image_name=output_image_name,
        generation_error=generation_error,
    )
    comparison_uri = _embed_image_data_uri(comparison_path, max_edge=1600)
    if comparison_uri is not None:
        comparison_html = (
            f'<img src="{_esc(comparison_uri)}" '
            'alt="Input references vs generated output board" '
            'style="width: 100%; height: auto; display: block; '
            'border-radius: 10px; border: 1px solid var(--border);">'
        )
    else:
        comparison_html = '<div class="placeholder">Comparison board unavailable.</div>'

    char_cards_html = "".join(
        _render_character_card(item, generator) for item in plan.selected_character_images
    )
    work_cards_html = "".join(
        _render_work_card(item, generator) for item in plan.selected_artist_works
    )

    output_img_path = output_dir / output_image_name
    output_uri = _embed_image_data_uri(output_img_path, max_edge=1152)
    if output_uri is not None:
        final_media_html = (
            f'<img src="{_esc(output_uri)}" '
            f'alt="Synthesized tattoo for {_esc(char_match.character.name)}">'
        )
    elif generation_error is not None and generation_error.strip():
        final_media_html = (
            '<div class="rejected-panel">'
            "<h3>Generation Error</h3>"
            f"<pre>{_esc(generation_error.strip())}</pre>"
            "</div>"
        )
    else:
        final_media_html = (
            '<div class="placeholder" style="height: 360px;">'
            f"No output image found at {_esc(output_image_name)}."
            "</div>"
        )

    brief_html = ""
    if refined_brief_text is not None and refined_brief_text.strip():
        brief_html = (
            '<div class="brief-box">'
            "<h3>Claude-Refined Art Direction Brief</h3>"
            f"<pre>{_esc(refined_brief_text.strip())}</pre>"
            "</div>"
        )

    compiled = plan.compiled_prompt
    lint_count = len(compiled.lint_issues)
    lint_badge_cls = "danger" if lint_count else "auto"
    lint_html = ""
    if compiled.lint_issues:
        lint_items = "".join(
            f"<li><strong>{_esc(issue.severity)}</strong> [{_esc(issue.code)}]: "
            f"{_esc(issue.message)}</li>"
            for issue in compiled.lint_issues
        )
        lint_html = (
            f"<details><summary>Lint issues ({lint_count})</summary>"
            f"<ul>{lint_items}</ul></details>"
        )

    whisk_text = (
        f"SUBJECT:\n{compiled.whisk_subject}\n\n"
        f"SCENE:\n{compiled.whisk_scene}\n\n"
        f"STYLE:\n{compiled.whisk_style}\n\n"
        "NEGATIVE CONSTRAINTS:\n"
        + "\n".join(f"- {item}" for item in compiled.negative_constraints)
    )

    char_grid_body = char_cards_html or '<div class="meta">No character references selected.</div>'
    work_grid_body = work_cards_html or '<div class="meta">No artist works selected.</div>'
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Geek Ink Execution · {_esc(plan.execution_id)}</title>
  <style>{REPORT_CSS}</style>
</head>
<body>
  <main class="container">
    <header class="hero">
      <div class="badges">
        <span class="badge accent">{_esc(plan.execution_id)}</span>
        <span class="badge">{_esc(plan.idea.placement)}</span>
        <span class="badge">{_esc(plan.idea.output_mode)}</span>
        <span class="badge">pool: {plan.candidate_pool_size}</span>
        <span class="badge">{_esc(generator)} · {_esc(model)}</span>
      </div>
      <h1>Geek Ink Execution Report</h1>
      <blockquote class="idea-quote">{_esc(plan.idea.prompt)}</blockquote>
    </header>

    <section class="section">
      <div class="section-head">
        <h2><span class="stage-tag">Overview</span>Input vs Output</h2>
        <span class="meta">Self-contained board embedded below and saved as comparison.png</span>
      </div>
      {comparison_html}
    </section>

    <section class="section">
      <div class="section-head">
        <h2><span class="stage-tag">Stage 1</span>Matched Character</h2>
        <span class="badge accent">score: {char_match.score:.2f}</span>
      </div>
      <div>
        <strong style="font-size: 1.15rem;">{_esc(char_match.character.name)}</strong>
        <span class="meta"> · {_esc(char_match.universe.name)}
          ({_esc(char_match.universe.category)})</span>
      </div>
      <div class="meta">{_esc(char_match.rationale)}</div>
      <div class="badges">{matched_terms_html or '<span class="meta">No matched terms</span>'}</div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2><span class="stage-tag">Stage 2</span>Selected Artist &amp; Suggestions</h2>
        <div class="badges">
          {mode_badge}
          <span class="badge accent">total: {breakdown.total_score:.4f}</span>
        </div>
      </div>
      <div class="two-col">
        <div style="display: flex; flex-direction: column; gap: 0.7rem;">
          <div>
            <strong style="font-size: 1.15rem;">{_esc(artist.name)}</strong>
            <span class="meta"> · {ig_html} · {_esc(artist.region)}</span>
          </div>
          <div class="meta">{_esc(artist.style_dna.substyle)}</div>
          <div class="signal-list">
            {_bar_row("style_mood", breakdown.style_mood_score)}
            {_bar_row("universe_affinity", breakdown.universe_affinity_score)}
            {_bar_row("placement_scale", breakdown.placement_scale_score)}
            {_bar_row("color_mode", breakdown.color_mode_score)}
          </div>
          <div class="meta">{_esc(selected_artist.rationale)}</div>
          <div class="badges">{artist_signals_html}</div>
        </div>
        <div>
          <table class="data-table">
            <thead>
              <tr>
                <th>Rank</th>
                <th>Top-3 Artist Suggestions</th>
                <th>Style</th>
                <th>Univ.</th>
                <th>Place</th>
                <th>Color</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>{suggestions_rows}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2><span class="stage-tag">Stage 3</span>Diverse Character References
          ({len(plan.selected_character_images)})</h2>
        <span class="meta">Selected from {plan.candidate_pool_size} candidate(s)</span>
      </div>
      <div class="card-grid-5">{char_grid_body}</div>
      {_render_rejected_panel(plan)}
      <div>
        <h3 style="margin: 0 0 0.5rem; font-size: 0.96rem;">Pairwise Cosine Similarity Heatmap</h3>
        {_render_heatmap(plan)}
      </div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2><span class="stage-tag">Stage 4</span>Adaptive Artist Works
          ({len(plan.selected_artist_works)})</h2>
        <span class="meta">Role: technique, line weight, shading &amp; layout only</span>
      </div>
      <div class="card-grid-3">{work_grid_body}</div>
    </section>

    <section class="section">
      <div class="section-head">
        <h2><span class="stage-tag">Stage 5</span>Final Synthesized Tattoo Image</h2>
        <div class="badges">
          <span class="badge accent">{_esc(generator)} / {_esc(model)}</span>
          <span class="badge {lint_badge_cls}">lint: {lint_count}</span>
        </div>
      </div>
      <div class="final-layout">
        <div class="final-image">{final_media_html}</div>
        <div style="display: flex; flex-direction: column; gap: 0.9rem;">
          {brief_html}
          {lint_html}
          <details open>
            <summary>Compiled prompt</summary>
            <pre>{_esc(compiled.universal_prompt)}</pre>
          </details>
          <details>
            <summary>Whisk pack</summary>
            <pre>{_esc(whisk_text)}</pre>
          </details>
        </div>
      </div>
    </section>
  </main>
</body>
</html>
"""
    report_path = output_dir / "report.html"
    tmp_path = report_path.with_suffix(".html.tmp")
    tmp_path.write_text(page, encoding="utf-8")
    tmp_path.replace(report_path)
    return report_path
