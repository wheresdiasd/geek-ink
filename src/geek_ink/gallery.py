"""Static HTML gallery builders for daily runs and the top-level run index."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from geek_ink.domain import RunManifest

GALLERY_CSS = """
:root {
  --bg: #0c0e13;
  --panel: #141821;
  --panel-alt: #1b202d;
  --border: #2a3244;
  --text: #e8edf5;
  --muted: #98a4ba;
  --accent: #4ecdc4;
  --warn: #f0b429;
  --err: #f25f5c;
  --ok: #5bd68a;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 2rem;
  font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
header {
  max-width: 1400px;
  margin: 0 auto 2rem;
  padding-bottom: 1rem;
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: 1rem;
}
h1 { margin: 0; font-size: 1.75rem; letter-spacing: 0.02em; }
.meta { color: var(--muted); font-size: 0.92rem; }
.grid {
  max-width: 1400px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(460px, 1fr));
  gap: 1.5rem;
}
.card {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.card img {
  width: 100%;
  height: auto;
  display: block;
  background: #08090d;
}
.placeholder {
  padding: 3rem 1.5rem;
  text-align: center;
  color: var(--muted);
  background: #08090d;
  border-bottom: 1px solid var(--border);
}
.card-body { padding: 1.25rem; display: flex; flex-direction: column; gap: 0.9rem; }
.badges { display: flex; flex-wrap: wrap; gap: 0.45rem; }
.badge {
  font-size: 0.78rem;
  padding: 0.2rem 0.55rem;
  border-radius: 999px;
  background: var(--panel-alt);
  border: 1px solid var(--border);
  color: var(--text);
}
.badge.completed, .badge.skipped { border-color: var(--ok); color: var(--ok); }
.badge.failed { border-color: var(--err); color: var(--err); }
.badge.warn { border-color: var(--warn); color: var(--warn); }
h2 { margin: 0; font-size: 1.2rem; }
table.dna {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.85rem;
}
table.dna th, table.dna td {
  text-align: left;
  padding: 0.35rem 0.5rem;
  border-top: 1px solid var(--border);
  vertical-align: top;
}
table.dna th { color: var(--muted); width: 28%; font-weight: 600; }
details {
  background: var(--panel-alt);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 0.6rem 0.8rem;
}
summary { cursor: pointer; font-weight: 600; font-size: 0.88rem; color: var(--accent); }
pre {
  white-space: pre-wrap;
  word-break: break-word;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.8rem;
  margin: 0.6rem 0 0;
  color: var(--text);
}
.index-table {
  max-width: 1100px;
  margin: 0 auto;
  width: 100%;
  border-collapse: collapse;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.index-table th, .index-table td {
  padding: 0.75rem 1rem;
  border-bottom: 1px solid var(--border);
  text-align: left;
}
.index-table th { background: var(--panel-alt); color: var(--muted); font-size: 0.85rem; }
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _render_item_card(run_dir: Path, item_dict: dict[str, Any]) -> str:
    brief_id = str(item_dict.get("brief_id", "unknown"))
    item_dir = run_dir / "items" / brief_id
    meta = _read_json_safe(item_dir / "metadata.json")
    whisk = _read_json_safe(item_dir / "whisk_pack.json")
    prompt_path = item_dir / "prompt.txt"
    prompt_text = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else ""

    status = str(item_dict.get("status", "unknown"))
    reused = bool(item_dict.get("reused", False))
    character_name = meta.get("character_name") or item_dict.get("character_id", "")
    universe_name = meta.get("universe_name") or item_dict.get("universe_id", "")
    artist_name = meta.get("artist_name") or item_dict.get("artist_id", "")
    artist_handle = meta.get("artist_handle") or ""
    placement = item_dict.get("placement", "")
    output_mode = item_dict.get("output_mode", "")
    cost = float(item_dict.get("estimated_cost_usd", 0.0))
    error = item_dict.get("error")

    img_rel = f"items/{brief_id}/output.png"
    img_path = run_dir / img_rel
    if img_path.is_file():
        media_html = (
            f'<img src="{_esc(img_rel)}" '
            f'alt="{_esc(character_name)} in {_esc(artist_name)} style">'
        )
    else:
        media_html = '<div class="placeholder">No output image generated.</div>'

    dna_raw = meta.get("style_dna")
    dna = dna_raw if isinstance(dna_raw, dict) else {}
    dna_rows = "".join(
        f"<tr><th>{_esc(key.replace('_', ' '))}</th><td>{_esc(val)}</td></tr>"
        for key, val in dna.items()
    )
    dna_html = f'<table class="dna">{dna_rows}</table>' if dna_rows else ""

    lint_raw = meta.get("lint_issues")
    lint_issues = lint_raw if isinstance(lint_raw, list) else []
    lint_badge_cls = "warn" if lint_issues else "completed"
    lint_badge = f'<span class="badge {lint_badge_cls}">lint: {len(lint_issues)}</span>'
    lint_details = ""
    if lint_issues:
        items_li = "".join(
            f"<li><strong>{_esc(issue.get('severity', ''))}</strong> "
            f"[{_esc(issue.get('code', ''))}]: {_esc(issue.get('message', ''))}</li>"
            for issue in lint_issues
            if isinstance(issue, dict)
        )
        lint_details = f"<details><summary>Lint issues</summary><ul>{items_li}</ul></details>"

    whisk_block = ""
    if whisk:
        whisk_text = (
            f"SUBJECT:\n{whisk.get('subject', '')}\n\n"
            f"SCENE:\n{whisk.get('scene', '')}\n\n"
            f"STYLE:\n{whisk.get('style', '')}"
        )
        whisk_block = (
            f"<details><summary>Whisk pack</summary><pre>{_esc(whisk_text)}</pre></details>"
        )

    error_html = (
        f'<div class="badge failed">Error: {_esc(error)}</div>' if error else ""
    )
    reused_badge = '<span class="badge">reused</span>' if reused else ""

    return (
        '<article class="card">'
        f"{media_html}"
        '<div class="card-body">'
        f"<h2>{_esc(character_name)}</h2>"
        f'<div class="meta">{_esc(universe_name)} · {_esc(artist_name)} {_esc(artist_handle)}</div>'
        '<div class="badges">'
        f'<span class="badge {_esc(status)}">{_esc(status)}</span>'
        f"{reused_badge}"
        f'<span class="badge">{_esc(placement)}</span>'
        f'<span class="badge">{_esc(output_mode)}</span>'
        f'<span class="badge">${cost:.4f}</span>'
        f"{lint_badge}"
        "</div>"
        f"{error_html}"
        f"{dna_html}"
        f"{lint_details}"
        f"<details><summary>Compiled prompt</summary><pre>{_esc(prompt_text)}</pre></details>"
        f"{whisk_block}"
        "</div>"
        "</article>"
    )


def build_run_gallery(run_dir: Path, manifest: RunManifest | None = None) -> Path:
    """Write runs/<date>/gallery.html from a RunManifest or manifest.json."""
    if manifest is None:
        manifest_path = run_dir / "manifest.json"
        manifest = RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))

    cards_html = "\n".join(
        _render_item_card(run_dir, item.model_dump()) for item in manifest.items
    )
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Geek Ink run {_esc(manifest.date)}</title>
  <style>{GALLERY_CSS}</style>
</head>
<body>
  <header>
    <div>
      <h1>Geek Ink daily run: {_esc(manifest.date)}</h1>
      <div class="meta">
        Provider: {_esc(manifest.provider)} |
        Items: {len(manifest.items)} / {manifest.count_requested} |
        Total estimated cost: ${manifest.total_estimated_cost_usd:.4f}
      </div>
    </div>
    <a href="../index.html">All daily runs</a>
  </header>
  <main class="grid">
    {cards_html}
  </main>
</body>
</html>
"""
    gallery_path = run_dir / "gallery.html"
    tmp_path = gallery_path.with_suffix(".html.tmp")
    tmp_path.write_text(page, encoding="utf-8")
    tmp_path.replace(gallery_path)
    return gallery_path


def build_index_gallery(runs_dir: Path) -> Path:
    """Write runs/index.html linking every daily run directory sorted newest first."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[str, str]] = []

    for child in runs_dir.iterdir():
        if not child.is_dir():
            continue
        manifest_path = child / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue

        completed = sum(1 for item in manifest.items if item.status in {"completed", "skipped"})
        failed = sum(1 for item in manifest.items if item.status == "failed")
        row_html = (
            "<tr>"
            f'<td><a href="{_esc(child.name)}/gallery.html">{_esc(manifest.date)}</a></td>'
            f"<td>{_esc(manifest.provider)}</td>"
            f"<td>{completed} / {manifest.count_requested}</td>"
            f"<td>{failed}</td>"
            f"<td>${manifest.total_estimated_cost_usd:.4f}</td>"
            "</tr>"
        )
        rows.append((manifest.date, row_html))

    rows.sort(key=lambda pair: pair[0], reverse=True)
    tbody = "\n".join(row for _, row in rows) if rows else (
        '<tr><td colspan="5" class="meta">No runs found yet.</td></tr>'
    )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Geek Ink runs</title>
  <style>{GALLERY_CSS}</style>
</head>
<body>
  <header>
    <div>
      <h1>Geek Ink daily runs</h1>
      <div class="meta">Total runs recorded: {len(rows)}</div>
    </div>
  </header>
  <table class="index-table">
    <thead>
      <tr>
        <th>Date</th>
        <th>Provider</th>
        <th>Completed</th>
        <th>Failed</th>
        <th>Estimated cost</th>
      </tr>
    </thead>
    <tbody>
      {tbody}
    </tbody>
  </table>
</body>
</html>
"""
    index_path = runs_dir / "index.html"
    tmp_path = index_path.with_suffix(".html.tmp")
    tmp_path.write_text(page, encoding="utf-8")
    tmp_path.replace(index_path)
    return index_path
