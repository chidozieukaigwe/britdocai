#!/usr/bin/env bash
set -euo pipefail

# Simple CI smoke check script to validate health and metrics endpoints after deploy.
# NOTE: This repo now uses BetterStack + a Vector collector for metrics ingestion.
# Prefer `scripts/betterstack_check.sh` in CI to validate ingestion into BetterStack.
# This script remains useful for a quick local readiness + metrics scrape sanity check.
# Usage: API_URL=http://my-api:8000 METRICS_AUTH_TOKEN=token ./scripts/ci_smoke_check.sh

API_URL=${API_URL:-http://localhost:8000}
METRICS_AUTH_TOKEN=${METRICS_AUTH_TOKEN:-}

echo "Checking readiness at ${API_URL}/health/ready"
http_status=$(curl -s -o /dev/null -w "%{http_code}" "${API_URL}/health/ready")
if [ "${http_status}" -ne 200 ]; then
  echo "Readiness probe failed with status ${http_status}"
  exit 2
fi
echo "Readiness OK"

echo "Checking metrics at ${API_URL}/metrics"
if [ -z "${METRICS_AUTH_TOKEN}" ]; then
  echo "METRICS_AUTH_TOKEN not set; attempting unauthenticated scrape"
  metrics_out=$(curl -s "${API_URL}/metrics" || true)
else
  metrics_out=$(curl -s -H "Authorization: Bearer ${METRICS_AUTH_TOKEN}" "${API_URL}/metrics" || true)
fi

if [ -z "${metrics_out}" ]; then
  echo "Metrics endpoint returned empty body"
  exit 3
fi

# Basic sanity check: ensure at least one known metric is present (auth or task metric)
echo "Searching for baseline metrics"
echo "${metrics_out}" | grep -E "invoice_created_total|task_success_total|auth_requests_total" >/dev/null || {
  echo "Baseline metrics not found in scrape output"
  exit 4
}

echo "Metrics OK"
echo "CI smoke checks passed"
