# Image providers and cost trade-offs

This document explains which image API to pair with `geek-ink` and lists the facts you need to pick a provider and claim Google AI Ultra developer credits.

## Provider comparison

Choose a provider based on multi-reference fidelity, API availability, and monthly credit coverage.

| Provider | Model | 1K cost | 2K cost | 4K cost | 4 images per day at 1K (30 days) | Env key |
| --- | --- | --- | --- | --- | --- | --- |
| `stub` | `pillow-proof-card-v1` | $0.0000 | $0.0000 | $0.0000 | $0.00 | None |
| `gemini` | `gemini-3.1-flash-image` | $0.0390 | $0.0504 | $0.1130 | $4.68 | `GEMINI_API_KEY` |
| `fal` | `fal-ai/flux-pro/kontext/multi` | $0.0400 | $0.0600 | $0.1000 | $4.80 | `FAL_KEY` |
| `bfl` | `flux-kontext-pro` | $0.0400 | $0.0500 | $0.0800 | $4.80 | `BFL_API_KEY` |

Costs above are single-shot estimates built into `src/geek_ink/providers.py`. Run `uv run geek-ink providers` to print the table alongside which keys are set in your environment.

## Monthly cost for 5 accepted images per day

A single generation rarely yields a final tattoo. At 30 days per month, 5 accepted assets per day equals 150 keepers per month.

- Light iteration (4 generations per keeper) equals 600 generations per month.
- Typical iteration (6 generations per keeper) equals 900 generations per month.
- Heavy iteration (10 generations per keeper) equals 1,500 generations per month.

### Metered APIs across iteration rates

| Provider and strategy | 4 gens/keeper (600/mo) | 6 gens/keeper (900/mo) | 10 gens/keeper (1,500/mo) | Notes |
| --- | --- | --- | --- | --- |
| Gemini Flash Image ($0.039 1K drafts, $0.0504 2K final) | $25.11 gross | $36.81 gross | $60.21 gross | Net $0/mo on Ultra 5x ($40 credit) up to about 900/mo and Ultra 20x ($100 credit) past 1,500/mo |
| Gemini Batch drafts ($0.0195 1K), sync edits ($0.039), 2K final | $19.26 gross | $28.04 gross | $45.59 gross | Half-price round-1 exploration through the Gemini Batch API |
| Gemini Flash drafts and Gemini Pro final ($0.139 final) | $38.40 gross | $50.10 gross | $73.50 gross | Model cascade cuts Pro-only spend ($125/mo at 6 gens/keeper) by 60 percent |
| fal.ai FLUX Kontext and FLUX.2 ($0.04 1K, $0.06 2K final) | $27.00 | $39.00 | $63.00 | Pay-as-you-go fallback |
| Black Forest Labs direct ($0.04 1K, $0.05 2K final) | $25.50 | $37.50 | $61.50 | Credit billing at $0.01 per credit |

Input tokens for two reference images add roughly $0.30 to $1.00 per month on Gemini at $0.30 per million input tokens.

### Interactive websites (flat-rate or credit buckets)

| Website | Monthly price | Included capacity | Effective cost per keeper (150/mo) | Best role |
| --- | --- | --- | --- | --- |
| Google Whisk (existing Ultra plan) | $0 incremental | 25,000 monthly credits shared with Flow | $0.00 | Local subject and style remixing via `whisk_pack.json` |
| Midjourney Web (Standard) | $30/mo ($24 annual) | 15 Fast GPU hrs (~900 fast gens) and unlimited Relax Mode | $0.20 | Strong `--sref` exploration; Stealth Mode requires Pro ($60/mo) |
| Adobe Firefly Web (Standard or Pro) | $9.99 or $19.99/mo | Unlimited standard image gens plus 2,000 or 4,000 premium credits | $0.07 or $0.13 | Strong web Generative Fill, but licensed data restricts many franchise characters |
| Recraft (Basic or Pro) | $12 or $20/mo ($10 or $16 annual) | 1,000 or 2,000 monthly credits, private, commercial rights | $0.08 or $0.13 | Vector SVG flash sheets and tattoo stencils |
| Ideogram (Plus) | $20/mo ($16 annual) | 2,400 priority credits and unlimited slow queue, private | $0.13 | Banners, comic lettering, and Japanese text |
| Leonardo.ai (Essential or Premium) | $12 or $30/mo | 8,500 or 25,000 fast tokens (plus relaxed on native at Premium) | $0.08 or $0.20 | Multi-model web workbench with canvas editing |

## Why `gemini` fits this MVP best

If you already pay for Google AI Ultra, your subscription includes monthly Google AI Studio developer credits. The 5x tier provides $40 per month, and the 20x tier provides $100 per month. At 5 keepers per day across 6 iterations with Gemini Batch drafts and synchronous edits, gross monthly spend is about $28.04, so the included credits cover the daily studio with room left over.

`GeminiImageProvider` also matches the multi-reference prompt design directly. It sends each reference image as a separate inline base64 part right after its text role tag (`[IMAGE 1: SUBJECT_REFERENCE]` or `[IMAGE 2: STYLE_REFERENCE]`).

## Google Whisk vs the Gemini API (VPS vs local)

Google AI Ultra includes 25,000 monthly credits in Google Whisk for interactive web use. Whisk separates subject, scene, and style slots in the UI, which makes it useful for manual refinement. Whisk has no public automated REST API, so `geek-ink` cannot run it inside an unattended daily batch.

On a remote Linux VPS over SSH, Antigravity `/browser` cannot attach to Chrome on your local computer, and the built-in side-panel browser is unavailable. Use `gemini` over HTTPS on the VPS for automated daily runs, and open Whisk on your local computer (or in a local non-SSH Antigravity window) to iterate by hand.

To bridge that gap, every run writes `whisk_pack.json` inside `runs/<date>/items/<brief_id>/`. Copy its `subject`, `scene`, and `style` values straight into Whisk when you want to iterate on a winning idea by hand.

## How to claim Google AI Ultra credits in Google AI Studio

Complete these steps once to bind your monthly credits to `GEMINI_API_KEY`.

1. Sign in to Google AI Studio with the same Google account that holds your Google AI Ultra subscription.
2. Open the billing or plan section in Google AI Studio and activate the monthly developer credits attached to your Ultra tier ($40 on 5x or $100 on 20x).
3. Create an API key linked to that billed project.
4. Export the key in your shell as `GEMINI_API_KEY` or store it in a local `.env` file that stays untracked by git.
5. Run `uv run geek-ink providers` and verify that the `Set` column for `gemini` reads `yes`.

## Notes on alternative providers

- **fal.ai FLUX Kontext and FLUX.2.** `FalImageProvider` targets `fal-ai/flux-pro/kontext/multi` and accepts multiple `image_urls` as data URIs or public URLs. It is a strong fallback when you want FLUX linework texture or want to compare two models side by side. Override the model with `GEEK_INK_FAL_MODEL`.
- **Black Forest Labs direct API.** `BflImageProvider` calls `https://api.bfl.ai/v1/flux-kontext-pro`, submits an async job, and polls `polling_url`. It accepts up to two local input images (`input_image` and `input_image_2`). Override the model with `GEEK_INK_BFL_MODEL`.
- **OpenAI GPT Image.** OpenAI offers competitive image editing quality, but this MVP leaves it out because `gemini` already covers multi-reference labeling inside your Ultra credits and `fal` or `bfl` cover FLUX.
- **Adobe Firefly Services API.** Adobe restricts Firefly Services API access to enterprise contracts rather than self-serve individual keys. It does not fit a personal file-backed MVP, so `geek-ink` does not ship a Firefly adapter.

## Provider config reference

Every live adapter reads its key and optional model override from environment variables.

- `GEMINI_API_KEY` and `GEEK_INK_GEMINI_MODEL` (default `gemini-3.1-flash-image`).
- `FAL_KEY` and `GEEK_INK_FAL_MODEL` (default `fal-ai/flux-pro/kontext/multi`).
- `BFL_API_KEY` and `GEEK_INK_BFL_MODEL` (default `flux-kontext-pro`).

All three HTTP adapters retry transient status codes `429`, `500`, `502`, `503`, and `504` up to two times with bounded backoff.
