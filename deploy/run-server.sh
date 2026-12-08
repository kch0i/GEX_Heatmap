#!/usr/bin/env bash
set -euo pipefail

# Wrapper for gex_heatmap.server that expands GEX_ALLOWED_ORIGINS into repeated
# --allowed-origin flags.

args=(
  --config /var/lib/gex_heatmap/config.json
  --data /var/lib/gex_heatmap/data
  --port 8101
)

raw_origins="${GEX_ALLOWED_ORIGINS:-http://127.0.0.1:8080}"
IFS=', ' read -r -a origins <<< "$raw_origins"
for origin in "${origins[@]}"; do
  if [ -n "$origin" ]; then
    args+=(--allowed-origin "$origin")
  fi
done

exec /opt/gex_heatmap/venv/bin/python -m gex_heatmap.server "${args[@]}"
