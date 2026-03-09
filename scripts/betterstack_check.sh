#!/usr/bin/env bash
# Local helper to verify BetterStack metric ingestion using BETTERSTACK_API_KEY from environment or .env
set -euo pipefail

# Load .env if present
if [ -f .env ]; then
  # shellcheck disable=SC1091
  set -o allexport
  # shellcheck source=/dev/null
  source .env
  set +o allexport
fi

if [ -z "${BETTERSTACK_API_KEY-}" ]; then
  echo "BETTERSTACK_API_KEY not set. Put it in .env or export it." >&2
  exit 1
fi

METRIC_NAME="${METRIC_NAME:-ocr_pipeline_jobs_completed_total}"

echo "Discovering BetterStack sources..."
SOURCES_URL="https://telemetry.betterstack.com/api/v2/sources"
srcs=$(curl -s -H "Authorization: Bearer ${BETTERSTACK_API_KEY}" "${SOURCES_URL}")
echo "$srcs" | jq -C '.' || true

SOURCE_ID=$(echo "$srcs" | jq -r '.data[0].id // empty')
if [ -z "$SOURCE_ID" ]; then
  echo "No source_id found. Ensure BETTERSTACK_API_KEY is valid and a source exists." >&2
  exit 2
fi

echo "Using source_id: $SOURCE_ID"

METRICS_URL="https://telemetry.betterstack.com/api/v2/sources/${SOURCE_ID}/metrics?name=${METRIC_NAME}&from=now-5m"
echo "Querying metrics: ${METRICS_URL}"
resp=$(curl -s -H "Authorization: Bearer ${BETTERSTACK_API_KEY}" "${METRICS_URL}")
echo "$resp" | jq -C '.' || true

if echo "$resp" | jq -e '.data | length > 0' >/dev/null 2>&1; then
  echo "Metric '${METRIC_NAME}' found in BetterStack source ${SOURCE_ID}"
  exit 0
else
  echo "Metric not found in source or API response unexpected" >&2
  exit 3
fi
