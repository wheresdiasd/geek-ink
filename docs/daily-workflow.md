# Manage references and schedule daily runs

This guide covers how to fetch Pinterest character references, add local artist style references, and automate daily `geek-ink` batches.

## Fetch character references from a Pinterest board RSS feed

Pinterest exposes public boards as RSS XML without an API key. Run `pinterest fetch` with `--source rss` and `--download` to cache verified images locally.

```bash
uv run geek-ink pinterest fetch \
	--source rss \
	--target "https://www.pinterest.com/YOUR_USER/YOUR_BOARD" \
	--limit 10 \
	--download \
	--dest-dir references/pinterest/guts
```

`RssPinterestSource` appends `.rss` when omitted and upgrades `/236x/` and `/474x/` thumbnail URLs to `/736x/`. `download_reference` strips unsafe filename characters and verifies each file with Pillow before writing it to disk.

## Search Pinterest keywords with SerpApi

If you need keyword search across public pins rather than a single board, use the `serpapi` adapter.

1. Set `SERPAPI_API_KEY` in your environment.
2. Query a character motif from `catalog/universes.json`.

```bash
export SERPAPI_API_KEY="your-serpapi-key"
uv run geek-ink pinterest fetch \
	--source serpapi \
	--target "malenia winged helm scarlet rot tattoo ref" \
	--limit 8 \
	--download \
	--dest-dir references/pinterest/malenia
```

## Read your own boards with Pinterest API v5

Pinterest API v5 does not provide open global keyword search over public pins. Use `--source api_v5` only to pull pins from boards that your authenticated account owns.

```bash
export PINTEREST_ACCESS_TOKEN="your-oauth-token"
uv run geek-ink pinterest fetch \
	--source api_v5 \
	--target "123456789012345678" \
	--limit 20 \
	--download \
	--dest-dir references/pinterest/spider_man
```

## Load local pin lists or directories

Use `--source local` to test offline or ingest curated files. Pass either a directory containing PNG, JPEG, or WebP images or a JSON file matching a list of pin objects.

```bash
uv run geek-ink pinterest fetch \
	--source local \
	--target references/pinterest/guts \
	--limit 10
```

## Add artist style reference images

Place up to two reference photos per artist profile under `references/artists/<artist_id>/`. Use IDs from `uv run geek-ink catalog list --artists`.

```bash
mkdir -p references/artists/michela_bottin
cp /path/to/style_sample.png references/artists/michela_bottin/
```

When `plan_daily_briefs` pairs a character with `michela_bottin`, it attaches local images from that folder as `STYLE_REFERENCE` inputs automatically. If the folder is empty, it falls back to a labeled `style_dna_placeholder` so offline runs still succeed.

When you place downloaded pins under `references/pinterest/<character_id>/`, `plan_daily_briefs` attaches them as `SUBJECT_REFERENCE` inputs automatically. Otherwise it uses `catalog/sample_pinterest_refs.json` or a labeled placeholder.

## Run a daily batch with `scripts/daily-run.sh`

Override defaults with environment variables when invoking the script.

```bash
DATE=2026-12-28 PROVIDER=gemini COUNT=4 MODE=on_skin RESOLUTION=2K ./scripts/daily-run.sh
```

The script calls `uv run geek-ink daily` and then `uv run geek-ink gallery build --runs-dir "$RUNS_DIR"` to refresh `runs/index.html`. Re-running for the same `DATE` skips already completed items without spending additional API credits.

## Schedule automatic daily runs with cron

Open your crontab with `crontab -e` and add a line pointing to your repository path.

```cron
0 8 * * * cd /home/dev/geek-ink && PROVIDER=gemini COUNT=4 MODE=flash_sheet RESOLUTION=1K ./scripts/daily-run.sh >> /tmp/geek-ink-daily.log 2>&1
```

To run inside Antigravity instead of system cron, configure a recurring schedule via `/schedule` with the command `cd /home/dev/geek-ink && ./scripts/daily-run.sh`.

## Rebuild galleries after manual edits

Run `gallery build` if you edit metadata files or delete an output item and want fresh HTML.

```bash
uv run geek-ink gallery build --runs-dir runs
```
