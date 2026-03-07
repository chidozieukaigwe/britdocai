#!/usr/bin/env bash
set -euo pipefail

# Small, deterministic smoke test for the canary instance.
# Usage: canary_smoke_test.sh <base_url>
# Example: ./canary_smoke_test.sh http://localhost:8081

BASE=${1:-http://localhost:8081}

echo "Running canary smoke tests against ${BASE}"

# 1) Health endpoint
echo "- health check"
curl -fsS --max-time 5 ${BASE}/health || { echo 'health check failed' >&2; exit 1; }

# 2) Basic read on root (adjust as needed for your app)
echo "- basic GET /"
curl -fsS --max-time 10 ${BASE}/ | head -n 1 >/dev/null || { echo 'basic GET failed' >&2; exit 1; }

# 3) (Optional) Small POST to exercise critical path. Uncomment and adjust.
# echo "- exercise POST /api/.."
# curl -fsS -X POST ${BASE}/api/ingest -H 'Content-Type: application/json' -d '{"test":true}' --max-time 10 || { echo 'critical POST failed' >&2; exit 1; }

echo "Smoke tests passed"
