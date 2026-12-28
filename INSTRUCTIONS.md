# Geek-Ink Project Instructions and Context

This file summarizes what `geek-ink` does, what is already built and verified, key decisions made during development, standing rules, and the next planned steps.

Repository: `https://github.com/wheresdiasd/geek-ink`

## Project Overview

`geek-ink` generates geek tattoo design ideas by combining diverse character references with tattoo artist style references. The MVP runs a 5-stage pipeline:

1. **Match character.** Score a user tattoo idea against `catalog/universes.json`.
2. **Select artist.** Suggest top 3 matching artists from `catalog/artists.json`, or pin one explicitly with `--artist`.
3. **Select 5 diverse character references.** Use Pillow pixel and semantic embeddings with Maximal Marginal Relevance (MMR) to reject near-duplicates while varying pose, angle, expression, and composition.
4. **Select 3 adaptive artist works.** Match artist works tagged by universe, character, composition, and technique to the selected character references.
5. **Generate and report.** Synthesize an image via the selected provider (`modal`, `gemini`, `fal`, `bfl`, `stub`, `agy`, `claude`, `claude+agy`), write an `1800x1120` side-by-side `comparison.png` board, and embed every image inline as base64 in a standalone `report.html`.

## Current Verified State

- **Core pipeline (`src/geek_ink/`):** `catalog.py`, `matcher.py`, `selector.py`, `prompt_engine.py`, `executor.py`, `execution_report.py`, `providers.py`, `pipeline.py`, `pinterest.py`, `gallery.py`, `works_catalog.py`, `cli.py`, and `cli_generators.py`.
- **Modal serverless GPU worker (`deploy/modal_tattoo_worker.py`):**
  - Uses ungated Hugging Face weights (no `HF_TOKEN` needed): `stabilityai/stable-diffusion-xl-base-1.0` (or `OnomaAIResearch/Illustrious-xl-early-release-v0` via `GEEK_INK_BASE_MODEL`), `h94/IP-Adapter` InstantStyle style-only block scale (`{"up": {"block_0": [0.0, style_scale, 0.0]}}`), and `diffusers/controlnet-canny-sdxl-1.0`.
  - Runs on Modal `L40S` (`~$0.0025` per image, covered by the `$30/mo` Modal Starter credit), caches weights on the persistent `geek-ink-weights` volume, and enforces bearer-token auth via the `geek-ink-api-auth` Modal secret.
- **Verified live Modal smoke test:**
  - Deployed `geek-ink-sdxl-ipadapter` and verified HTTP `401` on unauthenticated requests.
  - Ran the full 5-stage Spider-Man execution (`896x1152` RGB PNG, zero copyright refusal, pose transferred from ControlNet Canny and comic ink texture transferred from IP-Adapter).
  - Stopped the deployed app immediately after testing (`uvx modal app stop geek-ink-sdxl-ipadapter`), verified `State = stopped` and `Tasks = 0` via `uvx modal app list`.
- **Visual reporting:** Every run writes `comparison.png` (5 character refs, 3 style refs, and generated output side by side) and a self-contained `report.html` using inline base64 `data:image/...` URIs (zero relative `../` paths).
- **Catalog state:**
  - `catalog/universes.json` contains 8 geek universes and 28 characters (Marvel, DC, Star Wars, Disney, Capcom and fighting games, anime and manga, video games, sci-fi and fantasy).
  - `catalog/artists.json` (`{"artists": []}`) and `catalog/artist_works.json` (`{"works": []}`) are intentionally empty, ready to rebuild around the user's benchmark artist.
- **Verification suite:** `uv run pytest -v` passes (`110 passed`) using synthetic fixtures in `tests/fixture_catalog.py`. `ruff check .`, `mypy src tests`, and `bash -n scripts/deploy-modal.sh` pass with zero errors.

## Conversation Summary and Key Decisions

- **Why open-weight Modal SDXL instead of CLI image generators:** `agy` CLI (`gemini-nano-banana-3`) hit persistent HTTP `503` capacity errors and timeouts, and `claude` CLI (Canva MCP) refused copyrighted Marvel characters. The user reviewed real sample galleries and selected ungated SDXL / Illustrious XL + IP-Adapter (InstantStyle) + ControlNet Canny on Modal `L40S`.
- **Why the initial 50 artists were removed:** The initial researched artist list did not match the user's geek tattoo quality bar, so all 50 artists, 36 works, and local scraped artist folders were removed for a clean slate.
- **User benchmark artist:** **Pablo Frias** (`@pablo_frias.tattoo`, `https://pablofriastattoos.com`) was chosen as the quality reference for geek pop-realism tattoos (vibrant high-contrast color realism fusing Marvel, DC, video games, anime, and pop-art framing).
- **Instagram vs official artist websites:** Opening `https://www.instagram.com/pablo_frias.tattoo/` in headless VPS Chrome redirected to Instagram's login wall (HTTP `302`). Signing a personal Instagram account into a datacenter VPS risks Meta checkpoints or suspension. Prefer official artist portfolio sites such as `https://pablofriastattoos.com` (16 high-resolution works already identified, including Hulk Smash, Spider-Man, Venom, Wolverine, Doctor Strange, Green Goblin, Deadpool, Joker, Bowser, Link, Charizard, Kratos, Mega Man, and Luffy Gear 5).
- **Modal billing and deploy fixes:** Modal requires a card on file before enabling `L40S` GPUs even with `$30/mo` Starter credits. `scripts/deploy-modal.sh` passes `--with pillow --with pydantic` to `uvx modal deploy` because the isolated `uvx` environment lacks those packages.

## Standing Rules (from `AGENTS.md`)

- **Cloud and serverless GPU teardown:** Immediately after any one-off test, smoke check, or batch job finishes on paid or credit-backed compute (such as Modal), run `uvx modal app stop <app-name>`, verify live status with `uvx modal app list`, and report exact state and active task count. Never claim a shutdown ran without observed output.
- **Visual Input-vs-Output proof:** Every `geek-ink` run must generate `comparison.png` and a self-contained base64 `report.html` (no relative `../` image paths). When presenting runs in chat, show inputs and output visually in an artifact.
- **Strict prompt fidelity:** Never silently substitute unapproved models, providers, sources, or artists. Report the exact error and ask before changing direction.
- **Secrets hygiene:** Never print or commit `.env`, `GEEK_INK_MODAL_API_KEY`, or `~/.modal.toml`.

## Next Planned Steps

1. **Onboard benchmark artist `pablo_frias`:** Download the 16 works from `https://pablofriastattoos.com` (or use an explicit user-approved Instagram session), visually inspect them, extract his real `StyleDNA`, and add `pablo_frias` to `catalog/artists.json` and `catalog/artist_works.json`.
2. **Run Hulk x Pablo Frias on Modal `L40S`:** Add `hulk` under `marvel` in `catalog/universes.json`, gather diverse Hulk character references, run `geek-ink execute --generator modal`, present `comparison.png` and `report.html`, and immediately stop `geek-ink-sdxl-ipadapter`.
3. **Tune flash-sheet isolation and linework:** Tighten negative prompts so outputs render as clean isolated tattoo flash instead of full scenic backgrounds, tune `GEEK_INK_MODAL_CONTROLNET_SCALE` and `GEEK_INK_MODAL_STYLE_SCALE`, and test `OnomaAIResearch/Illustrious-xl-early-release-v0` as `GEEK_INK_BASE_MODEL`.
4. **Expand curated artist catalog:** Research and visually review 5 works per candidate artist against the Pablo Frias benchmark before adding any artist to `catalog/artists.json`.

## Quickstart Commands

Local verification (zero GPU spend):

```bash
uv run pytest -v
uv run ruff check .
uv run mypy src tests
bash -n scripts/deploy-modal.sh
```

Deploy Modal worker (requires `~/.modal.toml` and spend limit in Modal Billing):

```bash
./scripts/deploy-modal.sh
```

Run a generation against Modal:

```bash
set -a && source .env && set +a
uv run geek-ink execute \
  --idea "<tattoo idea>" \
  --artist <artist_id> \
  --placement forearm \
  --mode flash_sheet \
  --candidates-manifest <path-to-candidates.json> \
  --works-manifest <path-to-works.json> \
  --generator modal \
  --output-dir runs/<run-name>
```

Stop Modal immediately after a one-off run and verify:

```bash
uvx modal app stop geek-ink-sdxl-ipadapter
uvx modal app list
```
