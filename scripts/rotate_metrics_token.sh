#!/usr/bin/env bash
# Rotate or create a local metrics bearer token and optionally update Docker swarm secret.
# Usage:
#   ./scripts/rotate_metrics_token.sh           # writes token to monitoring/prometheus/secrets/metrics_bearer_token
#   ./scripts/rotate_metrics_token.sh --swarm    # also (re)creates docker secret `metrics_bearer_token` (requires swarm)

set -euo pipefail

OUT_PATH="monitoring/prometheus/secrets/metrics_bearer_token"
SWARM_UPDATE=false

if [ "${1-}" = "--swarm" ]; then
  SWARM_UPDATE=true
fi

# Generate a 32-byte base64 token
TOKEN=$(openssl rand -base64 32)

mkdir -p "$(dirname "$OUT_PATH")"
printf "%s" "$TOKEN" > "$OUT_PATH"
chmod 600 "$OUT_PATH"

echo "Wrote new token to $OUT_PATH (not committed)."

if [ "$SWARM_UPDATE" = true ]; then
  SWARM_STATE=$(docker info --format '{{.Swarm.LocalNodeState}}' 2>/dev/null || echo "inactive")
  if [ "$SWARM_STATE" != "active" ]; then
    echo "Docker swarm not active. Run 'docker swarm init' to enable secrets, or omit --swarm." >&2
    exit 1
  fi

  # Remove existing secret if present and create a new one
  if docker secret inspect metrics_bearer_token >/dev/null 2>&1; then
    docker secret rm metrics_bearer_token || true
  fi
  echo "$TOKEN" | docker secret create metrics_bearer_token - >/dev/null
  echo "Updated Docker secret: metrics_bearer_token"
fi

echo "Token rotation complete. Remember to rotate/replace tokens in CI and staging/production secret stores." 
