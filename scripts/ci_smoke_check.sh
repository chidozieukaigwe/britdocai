#!/usr/bin/env bash
set -euo pipefail

# Simple CI smoke check script to validate health and (Sentry) telemetry after deploy.
# This script now supports optionally emitting a non-fatal Sentry test event when
# `SENTRY_DSN` is provided. In strict CI mode (`STRICT_SMOKE=true`) the script
# will require `SENTRY_DSN` to be set and fail if it's missing.
# Usage:
#   API_URL=http://my-api:8000 SENTRY_DSN=... ./scripts/ci_smoke_check.sh

API_URL=${API_URL:-http://localhost:8000}
METRICS_AUTH_TOKEN=${METRICS_AUTH_TOKEN:-}
SENTRY_DSN=${SENTRY_DSN:-}
STRICT_SMOKE=${STRICT_SMOKE:-false}

echo "Checking readiness at ${API_URL}/health/ready"
http_status=$(curl -s -o /dev/null -w "%{http_code}" "${API_URL}/health/ready")
if [ "${http_status}" -ne 200 ]; then
  echo "Readiness probe failed with status ${http_status}"
  exit 2
fi
echo "Readiness OK"

echo "Telemetry check: Sentry (if configured)"
if [ -z "${SENTRY_DSN}" ] || [ "${SENTRY_DSN}" = "" ]; then
  if [ "${STRICT_SMOKE}" = "true" ]; then
    echo "STRICT_SMOKE=true but SENTRY_DSN is not set. Failing." >&2
    exit 3
  fi
  echo "SENTRY_DSN not set; skipping Sentry test event (non-fatal)."
  echo "CI smoke checks passed (telemetry check skipped)"
else
  echo "SENTRY_DSN present — sending a non-fatal test event to Sentry"
  # Use Python to send a small non-fatal event via sentry-sdk to avoid adding a hard dependency here.
  python - <<'PY'
import os
dsn = os.environ.get('SENTRY_DSN')
if not dsn:
    print('SENTRY_DSN not provided to Python runtime', flush=True)
    raise SystemExit(1)
try:
    import sentry_sdk
    sentry_sdk.init(dsn, default_integrations=False)
    with sentry_sdk.push_scope() as scope:
        scope.set_tag('ci_smoke', 'true')
        sentry_sdk.capture_message('CI smoke: non-fatal telemetry test')
    print('Sentry test event sent (non-fatal)')
except Exception as e:
    print('Failed to send Sentry test event:', str(e))
    raise
PY
  echo "CI smoke checks passed"
fi
