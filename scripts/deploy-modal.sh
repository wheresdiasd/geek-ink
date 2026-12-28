#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

ENV_FILE="${REPO_ROOT}/.env"
KEY_NAME="GEEK_INK_MODAL_API_KEY"
SECRET_NAME="geek-ink-api-auth"
WORKER_FILE="deploy/modal_tattoo_worker.py"

if [[ ! -f "${HOME}/.modal.toml" ]] && [[ -z "${MODAL_TOKEN_ID:-}" || -z "${MODAL_TOKEN_SECRET:-}" ]]; then
	echo "Error: Modal credentials were not found." >&2
	echo "Run 'uvx modal setup' or export MODAL_TOKEN_ID and MODAL_TOKEN_SECRET, then retry." >&2
	exit 1
fi

if [[ ! -f "$WORKER_FILE" ]]; then
	echo "Error: Missing worker file '${WORKER_FILE}'." >&2
	exit 1
fi

read_env_key() {
	local line val
	[[ -f "$ENV_FILE" ]] || return 0
	line="$(grep -E "^(export[[:space:]]+)?${KEY_NAME}=" "$ENV_FILE" | tail -n 1 || true)"
	[[ -n "$line" ]] || return 0
	val="${line#*=}"
	val="${val%$'\r'}"
	if [[ "$val" =~ ^\"(.*)\"$ || "$val" =~ ^\'(.*)\'$ ]]; then
		val="${BASH_REMATCH[1]}"
	fi
	printf '%s' "$val"
}

store_env_key() {
	local new_val="$1"
	local tmp_file line found=0
	tmp_file="$(mktemp "${REPO_ROOT}/.env.tmp.XXXXXX")"
	if [[ -f "$ENV_FILE" ]]; then
		while IFS= read -r line || [[ -n "$line" ]]; do
			line="${line%$'\r'}"
			if [[ "$found" -eq 0 && "$line" =~ ^(export[[:space:]]+)?${KEY_NAME}= ]]; then
				printf '%s=%s\n' "$KEY_NAME" "$new_val" >> "$tmp_file"
				found=1
			else
				printf '%s\n' "$line" >> "$tmp_file"
			fi
		done < "$ENV_FILE"
		if [[ "$found" -eq 0 ]]; then
			printf '%s=%s\n' "$KEY_NAME" "$new_val" >> "$tmp_file"
		fi
		cat "$tmp_file" > "$ENV_FILE"
		rm -f "$tmp_file"
	else
		printf '%s=%s\n' "$KEY_NAME" "$new_val" > "$tmp_file"
		install -m 600 "$tmp_file" "$ENV_FILE"
		rm -f "$tmp_file"
	fi
}

env_file_key="$(read_env_key)"
api_key="${GEEK_INK_MODAL_API_KEY:-}"

if [[ -n "$api_key" ]]; then
	if [[ -z "$env_file_key" ]]; then
		store_env_key "$api_key"
		echo "Using ${KEY_NAME} from the environment and saved it to .env."
	elif [[ "$env_file_key" != "$api_key" ]]; then
		echo "Warning: ${KEY_NAME} in the environment differs from .env; using the environment value." >&2
	else
		echo "Using existing ${KEY_NAME} from the environment."
	fi
elif [[ -n "$env_file_key" ]]; then
	api_key="$env_file_key"
	echo "Using existing ${KEY_NAME} from .env."
else
	api_key="$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")"
	store_env_key "$api_key"
	echo "Generated ${KEY_NAME} and saved it to .env."
fi

echo "Updating Modal secret '${SECRET_NAME}'..."
uvx modal secret create --force "$SECRET_NAME" "${KEY_NAME}=${api_key}"

echo "Deploying ${WORKER_FILE}..."
uvx --with pillow --with pydantic modal deploy deploy/modal_tattoo_worker.py

cat <<'EOF'

Next steps:
1. Copy the endpoint URL printed by Modal above into MODAL_ENDPOINT_URL in .env.
2. Export your .env values into the current shell:
	set -a && source .env && set +a
3. Run a Modal execution against a configured artist profile:
	uv run geek-ink execute \
		--idea "Spider-Man perched mid-leap in rain with gritty comic book chiaroscuro ink, halftone shards, and crimson accent on forearm" \
		--artist <artist_id> \
		--placement forearm \
		--mode flash_sheet \
		--candidates-manifest runs/working-example/candidates/spider_man/candidates.json \
		--generator modal \
		--output-dir runs/working-example/demo-spider-man
EOF
