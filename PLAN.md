# Geek-ink plan

This plan defines a tiered draft-and-refine geek tattoo studio targeting 5 accepted assets per day (150 per month). Each design pairs a Pinterest character reference with a tattoo artist style reference under a strict cost per accepted asset budget.

## Current state (MVP v1)

The repository already ships a file-backed Python CLI and static review gallery with no database or frontend server.

- `catalog/universes.json` stores 8 geek universes and 28 characters (Marvel, DC, Star Wars, Disney, Capcom and fighting games, anime and manga, video games, and sci-fi and fantasy).
- `catalog/artists.json` stores 50 researched Instagram geek tattoo artist style profiles with verified handles, `instagram_url`, `category`, `pinterest_queries`, and structured `StyleDNA` fields.
- `src/geek_ink/prompt_engine.py` compiles role-separated multi-reference prompts (`[IMAGE 1: SUBJECT_REFERENCE]` and `[IMAGE 2: STYLE_REFERENCE]`) and runs a deterministic static linter.
- `src/geek_ink/pinterest.py` exposes `rss`, `serpapi`, `api_v5`, and `local` Pinterest adapters.
- `src/geek_ink/providers.py` exposes `stub`, `gemini`, `fal`, and `bfl` image generation adapters with retries and typed errors.
- `src/geek_ink/pipeline.py` plans deterministic daily briefs, writes `prompt.txt`, `whisk_pack.json`, `metadata.json`, and `output.png`, and skips completed items on rerun.
- `src/geek_ink/gallery.py` renders dark-mode static HTML at `runs/<date>/gallery.html` and `runs/index.html`.
- `src/geek_ink/cli.py` and `scripts/daily-run.sh` provide the command-line shell and runnable daily batch script.

## VPS vs local workflow split

Remote SSH sessions on a Linux VPS cannot attach `/browser` to Chrome on your local computer, and the Antigravity side-panel browser is unavailable over SSH. That splits Google AI Ultra usage into two clean paths.

| Path | Runs where | Google AI Ultra benefit | Automation level | Best for |
| --- | --- | --- | --- | --- |
| Path A (Gemini Image API) | Directly on the Linux VPS via `geek-ink` | $40/mo (5x tier) or $100/mo (20x tier) Google AI Studio developer credits | Fully automated HTTPS calls (`gemini` provider) | Daily 5-keeper batch pipeline, cron, or `/schedule` |
| Path B (Google Whisk web app) | Local computer browser (or VPS Chrome over VNC) | 25,000 monthly AI credits shared with Flow | Manual paste from `whisk_pack.json`, or `/browser` in a local non-SSH session | Interactive visual remixing with zero extra spend |

Path A is the primary automated backend. Every daily run still exports `whisk_pack.json` so you can drop any winning brief into Google Whisk on your local computer.

## Monthly cost model for 5 accepted images per day

A single API call rarely produces a final tattoo. At 30 days per month, 5 keepers per day equals 150 accepted assets per month.

- Light iteration (4 generations per keeper) equals 20 generations per day and 600 per month.
- Typical iteration (6 generations per keeper) equals 30 generations per day and 900 per month.
- Heavy iteration (10 generations per keeper) equals 50 generations per day and 1,500 per month.

### Metered API providers (automated)

| Provider and strategy | 4 gens/keeper (600/mo) | 6 gens/keeper (900/mo) | 10 gens/keeper (1,500/mo) | Notes |
| --- | --- | --- | --- | --- |
| Gemini Flash Image ($0.039 1K drafts, $0.0504 2K final) | $25.11 gross | $36.81 gross | $60.21 gross | Net $0/mo on Ultra 5x ($40 credit) up to about 900/mo and Ultra 20x ($100 credit) past 1,500/mo |
| Gemini Batch drafts ($0.0195 1K), sync edits ($0.039), 2K final | $19.26 gross | $28.04 gross | $45.59 gross | Cuts round-1 exploration cost by 50 percent via the Gemini Batch API |
| Gemini Flash drafts and Gemini Pro final ($0.139 final, model cascade) | $38.40 gross | $50.10 gross | $73.50 gross | Beats running Pro on every call ($125/mo at 6 gens/keeper) by 60 percent |
| fal.ai FLUX Kontext and FLUX.2 ($0.04 1K, $0.06 2K final) | $27.00 | $39.00 | $63.00 | Pay-as-you-go fallback with strong structural consistency |
| Black Forest Labs direct ($0.04 1K, $0.05 2K final) | $25.50 | $37.50 | $61.50 | Credit billing at $0.01 per credit |

Input tokens for two reference images add roughly $0.30 to $1.00 per month on Gemini at $0.30 per million input tokens.

### Interactive websites (flat-rate or credit buckets)

| Website | Monthly price | Included capacity | Effective cost per keeper (150/mo) | Role in this workflow |
| --- | --- | --- | --- | --- |
| Google Whisk (existing Ultra plan) | $0 incremental | 25,000 monthly credits shared with Flow | $0.00 | Zero-extra-cost subject and style remixing via `whisk_pack.json` |
| Midjourney Web (Standard) | $30/mo ($24 annual) | 15 Fast GPU hrs (~900 fast gens) and unlimited Relax Mode | $0.20 | Strongest `--sref` style transfer and 4-up grids; private Stealth Mode requires Pro ($60/mo) |
| Adobe Firefly Web (Standard or Pro) | $9.99 or $19.99/mo | Unlimited standard image gens plus 2,000 or 4,000 premium credits | $0.07 or $0.13 | Strong web Generative Fill and sliders, but licensed data blocks or sanitizes many Marvel, DC, and Disney characters |
| Recraft (Basic or Pro) | $12 or $20/mo ($10 or $16 annual) | 1,000 or 2,000 monthly credits, private, commercial rights | $0.08 or $0.13 | Clean vector SVG flash sheets and stencil export |
| Ideogram (Plus) | $20/mo ($16 annual) | 2,400 priority credits and unlimited slow queue, private | $0.13 | Strong lettering, comic banners, and Japanese text |
| Leonardo.ai (Essential or Premium) | $12 or $30/mo | 8,500 or 25,000 fast tokens (plus relaxed on native at Premium) | $0.08 or $0.20 | Multi-model web workbench with canvas editing |

Adobe Firefly Services API stays excluded because Adobe restricts API access to enterprise contracts rather than self-serve developer keys.

### Recommended budget stack

- Lowest-cost automated stack ($0/mo net on existing Google AI Ultra). Claim the $40/mo or $100/mo Google AI Studio developer credits for `geek-ink` using Gemini Batch drafts and synchronous multi-turn edits ($28.04/mo gross at 6 iterations per keeper). Pair it with Google Whisk locally for manual remixes.
- Optional hybrid stack ($20 to $30/mo incremental). Add Midjourney Standard ($30/mo) for unlimited Relax Mode `--sref` exploration or Recraft Pro ($20/mo) for vector stencil cleanup.

## Pinterest ingestion plan

Official Pinterest API v5 does not expose an open global keyword search endpoint for public pins. `src/geek_ink/pinterest.py` models four explicit ingestion paths so the workflow stays reliable.

- `rss` fetches public Pinterest board RSS XML feeds and upgrades thumbnail URLs to higher resolution `i.pinimg.com` images.
- `serpapi` runs global public Pinterest keyword search through `SERPAPI_API_KEY`.
- `api_v5` reads user-owned boards via `PINTEREST_ACCESS_TOKEN`.
- `local` loads curated JSON manifests or local files from `references/pinterest/` and `catalog/sample_pinterest_refs.json`.

## Prompt engineering and guardrails

Every compiled prompt enforces strict separation between subject and style references.

- `[IMAGE 1: SUBJECT_REFERENCE]` transfers character identity, silhouette, costume motifs, and iconic props only (spatial conditioning).
- `[IMAGE 2: STYLE_REFERENCE]` transfers line weight, needle shading, color discipline, and contrast handling only (style-preserving conditioning).
- Prompts forbid copying the pose, subject matter, watermark, or signature from the style reference.
- Tattooability physics enforce 2-meter silhouette readability, negative-space skin breathing room, line-weight hierarchy, and healed ink contrast.
- `flash_sheet` renders flat white or parchment studio sheets with zero limb distortion; `on_skin` renders healed matte studio ink conforming to muscle contour.
- Copyright caveat. Franchise ownership (Marvel, DC, Star Wars, Disney, Capcom) is independent of your AI provider's commercial license.
- Artist consent caveat. Focus style references on technique rather than publishing outputs marketed as exact reproductions of a living tattoo artist's portfolio.

## Roadmap

### Phase 2 (draft-and-refine economics)

1. Add multi-candidate draft generation (`--candidates N`) so each brief produces a contact sheet instead of a single shot.
2. Add Gemini Batch API support for overnight round-1 exploration at a 50 percent discount.
3. Add `geek-ink refine <brief_id> --instruction "..."` for multi-turn in-context image editing that preserves character identity.
4. Track every attempt and accepted flag in `RunManifest` so `geek-ink providers` and `gallery.html` report true cost per accepted asset.

### Phase 3 (conditioning and repair)

1. Add optional spatial conditioning guides (line-art or pose extraction from Pinterest references) before calling FLUX or Recraft.
2. Add masked inpainting workflows (`FLUX Fill` or web export) to repair hands, eyes, or tangent lines without full rerolls.
3. Evaluate a lightweight local web review UI only if the CLI and static HTML gallery stop fitting daily triage.

## Open decisions

1. Claim Google AI Ultra credits in Google AI Studio and set `GEMINI_API_KEY` (or choose `FAL_KEY` or `BFL_API_KEY` as the first live provider).
2. Choose the primary Pinterest source for daily runs (`rss` board URLs, `serpapi` keyword search, or curated `local` folders).
3. Decide whether to schedule `scripts/daily-run.sh` with `cron` or Antigravity `/schedule`.
