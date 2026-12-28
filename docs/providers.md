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

Costs above are estimates built into `src/geek_ink/providers.py`. Run `uv run geek-ink providers` to print the table alongside which keys are set in your environment.

## Why `gemini` fits this MVP best

If you already pay for Google AI Ultra, your subscription includes monthly Google AI Studio developer credits. The 5x tier provides $40 per month, and the 20x tier provides $100 per month. At 4 images per day and 1K resolution, a full month of `gemini-3.1-flash-image` costs about $4.68, so the included credits cover the daily batch with room left for 2K or 4K re-renders.

`GeminiImageProvider` also matches the multi-reference prompt design directly. It sends each reference image as a separate inline base64 part right after its text role tag (`[IMAGE 1: SUBJECT_REFERENCE]` or `[IMAGE 2: STYLE_REFERENCE]`).

## Google Whisk vs the Gemini API

Google AI Ultra includes 25,000 monthly credits in Google Whisk for interactive web use. Whisk separates subject, scene, and style slots in the UI, which makes it useful for manual refinement. Whisk has no public automated REST API, so `geek-ink` cannot run it inside an unattended daily batch.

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
