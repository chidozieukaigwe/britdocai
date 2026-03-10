#!/usr/bin/env bash
set -euo pipefail

# betterstack_check.sh
# - Reads BETTERSTACK_API_KEY from environment or .env (safely)
# - Probes the documented Telemetry API endpoints
#   * List sources:  GET ${BETTERSTACK_BASE_URL:-https://telemetry.betterstack.com}/api/v1/sources
#   * List metrics:  GET ${BETTERSTACK_BASE_URL:-https://telemetry.betterstack.com}/api/v2/sources/{id}/metrics

METRIC_NAME="${METRIC_NAME:-ocr_pipeline_jobs_completed_total}"

read_api_key() {
  if [ -n "${BETTERSTACK_API_KEY-}" ]; then
    printf '%s' "$BETTERSTACK_API_KEY"
    return 0
  fi
  if [ -f .env ]; then
    # prefer exact match; support quoted values
    line=$(grep -m1 '^BETTERSTACK_API_KEY=' .env || true)
    if [ -n "$line" ]; then
      val=$(printf '%s' "$line" | sed 's/^BETTERSTACK_API_KEY=//; s/^"//; s/"$//')
      printf '%s' "$val"
      return 0
    fi
  fi
  return 1
}

API_KEY="$(read_api_key || true)"
if [ -z "$API_KEY" ]; then
  echo "BETTERSTACK_API_KEY not set. Put it in .env or export it." >&2
  exit 1
fi

# Allow overriding the base URL (useful for private deploys)
BASE_URL="${BETTERSTACK_BASE_URL:-https://telemetry.betterstack.com}"

echo "Probing BetterStack Telemetry API on base: ${BASE_URL}"

probe_url() {
  url="$1"
  tmp=$(mktemp)
  # save body to tmp and print status
  status=$(curl -s -w "%{http_code}" -H "Authorization: Bearer ${API_KEY}" "$url" -o "$tmp" || true)
  body=$(cat "$tmp" || true)
  rm -f "$tmp"
  printf '%s\n' "$status" "$(printf '%s' "$body" | head -c 10240)"
}

# 1) List sources (documented endpoint: /api/v1/sources)
SOURCES_URL="${BASE_URL}/api/v1/sources?page=1&per_page=10"
echo "-> Listing sources: ${SOURCES_URL}"
out=$(probe_url "$SOURCES_URL") || true
status=$(printf '%s' "$out" | sed -n '1p')
body=$(printf '%s' "$out" | sed -n '2,$p')

if [ "$status" != "200" ]; then
  echo "Sources endpoint returned HTTP ${status}. Response snippet:" >&2
  printf '%s\n' "$body" | sed -n '1,20p' >&2
  echo "If this is 404/HTML, you may be using the wrong base URL or an API key without Telemetry scope." >&2
  exit 2
fi

if ! printf '%s' "$body" | jq . >/dev/null 2>&1; then
  echo "Sources endpoint returned non-JSON response. Snippet:" >&2
  printf '%s\n' "$body" | sed -n '1,40p' >&2
  exit 3
fi

echo "Sources response (first source shown):"
printf '%s' "$body" | jq -C '.data[0]' || true
SOURCE_ID=$(printf '%s' "$body" | jq -r '.data[0].id // empty')
if [ -z "$SOURCE_ID" ]; then
  echo "No source id found in response. Ensure your API key has Telemetry scope and a source exists." >&2
  exit 4
fi

echo "Using source id: $SOURCE_ID"

# 2) List metrics for that source (documented endpoint: /api/v2/sources/{id}/metrics)
METRICS_URL="${BASE_URL}/api/v2/sources/${SOURCE_ID}/metrics?page=1&per_page=50"
echo "-> Listing metrics for source ${SOURCE_ID}: ${METRICS_URL}"
out=$(probe_url "$METRICS_URL") || true
status=$(printf '%s' "$out" | sed -n '1p')
body=$(printf '%s' "$out" | sed -n '2,$p')

if [ "$status" != "200" ]; then
  echo "Metrics endpoint returned HTTP ${status}. Response snippet:" >&2
  printf '%s\n' "$body" | sed -n '1,20p' >&2
  exit 5
fi

if ! printf '%s' "$body" | jq . >/dev/null 2>&1; then
  echo "Metrics endpoint returned non-JSON response. Snippet:" >&2
  printf '%s\n' "$body" | sed -n '1,40p' >&2
  exit 6
fi

echo "Metrics response (first 5 metrics):"
printf '%s' "$body" | jq -C '.data[0:5]' || true

if printf '%s' "$body" | jq -e --arg NAME "$METRIC_NAME" '.data | map(.attributes.name) | index($NAME) != null' >/dev/null 2>&1; then
  echo "Metric '${METRIC_NAME}' found in source ${SOURCE_ID}"
  exit 0
else
  echo "Metric '${METRIC_NAME}' not found in source ${SOURCE_ID}." >&2
  echo "Available metric names (first 20):" >&2
  printf '%s' "$body" | jq -r '.data[].attributes.name' | sed -n '1,20p' >&2
  exit 7
fi
