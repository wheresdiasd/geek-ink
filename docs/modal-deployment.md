# Deploy the Modal tattoo worker

Use this guide to deploy `deploy/modal_tattoo_worker.py` on Modal and run `geek-ink` against your own L40S endpoint.

`SDXL`, `Illustrious XL`, `h94/IP-Adapter`, and `diffusers/controlnet-canny-sdxl-1.0` are all ungated on Hugging Face. You do not need `HF_TOKEN` to download weights or run this worker.

## Prerequisites

Install `uv` and Python 3.12 or newer on your machine. Create a Modal account before you start.

## 1. Authenticate with Modal

Run the Modal setup command and complete sign-in in your browser.

```bash
uvx modal setup
```

Modal saves credentials in `~/.modal.toml`. If you prefer environment variables in CI, export `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` instead.

## 2. Set a hard spend cap in Modal Billing

Set a spend limit before you deploy a GPU endpoint.

1. Open the Modal dashboard in your browser.
2. Open **Billing**.
3. Set a hard monthly spend cap that matches your budget.

Your Starter account includes `$30` per month in free compute credit. A hard cap stops billing if a loop or retry spike exceeds that limit.

## 3. Deploy the worker script

Run the deploy script from the repository root.

```bash
./scripts/deploy-modal.sh
```

The script performs these actions.

1. It checks for `~/.modal.toml`, or both `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`.
2. It reads `GEEK_INK_MODAL_API_KEY` from your environment or `.env`. If both are empty, it generates a token and writes it to `.env` without printing the value.
3. It creates or updates the Modal secret `geek-ink-api-auth` with `GEEK_INK_MODAL_API_KEY`.
4. It runs `uvx modal deploy deploy/modal_tattoo_worker.py`.

Copy the endpoint URL printed at the end of the deploy output.

## 4. Configure `.env`

Copy `.env.example` to `.env` if `.env` does not exist yet, then set the Modal values. Do not commit `.env` to git.

```bash
MODAL_ENDPOINT_URL=https://your-workspace--modal-tattoo-worker.modal.run
GEEK_INK_MODAL_API_KEY=your-generated-key
GEEK_INK_MODAL_STYLE_SCALE=0.85
GEEK_INK_MODAL_CONTROLNET_SCALE=0.55
GEEK_INK_MODAL_STEPS=30
```

Keep the `GEEK_INK_MODAL_API_KEY` value that `./scripts/deploy-modal.sh` wrote to `.env`. Replace the placeholder `MODAL_ENDPOINT_URL` with the URL printed in step 3.

The three tuning variables control worker inference defaults.

- `GEEK_INK_MODAL_STYLE_SCALE` sets the IP-Adapter style weight. The default is `0.85`.
- `GEEK_INK_MODAL_CONTROLNET_SCALE` sets the Canny ControlNet weight. The default is `0.55`.
- `GEEK_INK_MODAL_STEPS` sets the diffusion step count. The default is `30`.

## 5. Run a live Modal execution test

Load `.env` into your current shell because `geek-ink` reads environment variables directly.

```bash
set -a && source .env && set +a
```

Run `uv run geek-ink execute` with `--generator modal` against a configured artist profile and output directory.

```bash
uv run geek-ink execute \
	--idea "Spider-Man perched mid-leap in rain with gritty comic book chiaroscuro ink, halftone shards, and crimson accent on forearm" \
	--artist <artist_id> \
	--placement forearm \
	--mode flash_sheet \
	--candidates-manifest runs/working-example/candidates/spider_man/candidates.json \
	--works-manifest <path-to-works.json> \
	--generator modal \
	--output-dir runs/working-example/demo-spider-man
```

The command writes `output.png`, `plan.json`, `prompt.txt`, `whisk_pack.json`, and `report.html` under `runs/working-example/demo-spider-man`. Open `runs/working-example/demo-spider-man/report.html` in a browser to inspect the result.

## 6. Switch to Illustrious XL for anime and manga work

The worker accepts `GEEK_INK_BASE_MODEL` to select its Hugging Face checkpoint. Set `GEEK_INK_BASE_MODEL` to `OnomaAIResearch/Illustrious-xl-early-release-v0` when you want anime or manga linework.

```bash
export GEEK_INK_BASE_MODEL="OnomaAIResearch/Illustrious-xl-early-release-v0"
./scripts/deploy-modal.sh
```

If your Modal app reads environment variables from the dashboard instead of deploy time, set `GEEK_INK_BASE_MODEL` there and run `./scripts/deploy-modal.sh` again. `OnomaAIResearch/Illustrious-xl-early-release-v0` is ungated on Hugging Face, so you still do not need `HF_TOKEN`.

## L40S cost breakdown

A warm L40S run costs about `$0.0025` per SDXL or Illustrious XL image. At 5 accepted keepers per day across 30 days, you produce 150 keepers per month.

| Iterations per keeper | Images per month | Gross L40S cost per month | Net cost with `$30` Starter credit |
| --- | --- | --- | --- |
| 4 | 600 | `~$1.50` | `~$0.00` per month |
| 6 | 900 | `~$2.25` | `~$0.00` per month |
| 10 | 1,500 | `~$3.75` | `~$0.00` per month |

At 6 iterations per keeper, gross spend is about `$2.25` per month. Modal's `$30` per month Starter credit covers that workload. Net spend stays at `~$0.00` per month with credit left over for cold starts and tests.
