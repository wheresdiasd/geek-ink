---
description: geek-ink rules for self-contained visual run reports and Modal GPU worker lifecycle.
---

# geek-ink Rules

## Visual Input-vs-Output Proof on Every Run

- Every `geek-ink` generation run must generate a visual side-by-side comparison (`comparison.png`) and a self-contained `report.html` using inline base64 `data:image/...` URIs.
- Never use relative `../` image paths in `report.html` that break when opened outside the repo directory.
- When presenting run results in chat, display the inputs and generated output visually in an artifact.

## Modal Worker Lifecycle (`geek-ink-sdxl-ipadapter`)

- Deploy with `./scripts/deploy-modal.sh` (which passes `--with pillow --with pydantic` to `uvx modal deploy`).
- Stop `geek-ink-sdxl-ipadapter` immediately after one-off tests finish (`uvx modal app stop geek-ink-sdxl-ipadapter`) and confirm `State = stopped` and `Tasks = 0` via `uvx modal app list`. Weights remain cached on the `geek-ink-weights` volume across stops.
- Never print `GEEK_INK_MODAL_API_KEY`, `.env`, or `~/.modal.toml` contents.
