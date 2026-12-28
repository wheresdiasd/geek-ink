# Geek ink quickstart

Follow this tutorial to install `geek-ink`, run a zero-cost daily tattoo idea batch, and view the generated HTML gallery. You will end up with a `runs/<date>/gallery.html` page containing four dark-studio proof cards, compiled prompts, and Whisk copy blocks.

## Prerequisites

Install Python 3.12 or newer and `uv`. You do not need any image API key to finish this tutorial.

## 1. Sync dependencies

Run `uv sync` inside the repository root.

```bash
uv sync
```

You should see `uv` create `.venv` and install `pydantic`, `httpx`, `pillow`, and the `geek-ink` command.

## 2. Run a zero-cost batch

Run the daily batch script with the default `stub` provider.

```bash
./scripts/daily-run.sh
```

The command creates a folder under `runs/` named for today's date in `YYYY-MM-DD` format. You should see four lines ending in `completed`, a `Gallery:` path, and an `Index:` path.

## 3. Open the gallery

Open `runs/index.html` in your browser and click today's date link.

Each card in `runs/<date>/gallery.html` displays these outputs.

- A 1024x1024 PNG proof card generated offline by `StubImageProvider`.
- The character name, universe badge, artist handle, placement, output mode, and lint issue count.
- A table listing all eight `style_dna` fields for the paired artist profile.
- Collapsible **Compiled prompt** and **Whisk pack** sections.

## 4. Verify idempotency

Run the script a second time for the same date.

```bash
./scripts/daily-run.sh
```

Every item prints `skipped (reused)` and reports `$0.0000`. The pipeline leaves existing `output.png` files untouched. Pass `--force` to `uv run geek-ink daily` when you want to regenerate images.

## 5. Switch to a live image provider

Set `GEMINI_API_KEY` or `FAL_KEY` in your shell, then pass `PROVIDER=gemini` or `PROVIDER=fal`.

```bash
export GEMINI_API_KEY="your-key-here"
PROVIDER=gemini COUNT=4 RESOLUTION=1K ./scripts/daily-run.sh
```

Check configured keys and estimated daily spend with `uv run geek-ink providers`.

## Next steps

- Read [PLAN.md](PLAN.md) for the reframed tiered draft-and-refine plan, monthly budget, and roadmap.
- Read [docs/providers.md](docs/providers.md) to compare API costs and claim Google AI Ultra credits.
- Read [docs/prompting.md](docs/prompting.md) to understand role separation and Whisk exports.
- Read [docs/daily-workflow.md](docs/daily-workflow.md) to wire Pinterest boards, artist reference folders, and daily scheduling.
