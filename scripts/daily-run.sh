#!/usr/bin/env bash
set -euo pipefail

PROVIDER="${PROVIDER:-stub}"
COUNT="${COUNT:-4}"
MODE="${MODE:-flash_sheet}"
RESOLUTION="${RESOLUTION:-1K}"
RUNS_DIR="${RUNS_DIR:-runs}"

args=(
	daily
	--provider "$PROVIDER"
	--count "$COUNT"
	--mode "$MODE"
	--resolution "$RESOLUTION"
	--runs-dir "$RUNS_DIR"
)

if [[ -n "${DATE:-}" ]]; then
	args+=(--date "$DATE")
fi

uv run geek-ink "${args[@]}"
uv run geek-ink gallery build --runs-dir "$RUNS_DIR"
