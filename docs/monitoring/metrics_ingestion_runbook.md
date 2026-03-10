# Metrics Ingestion Runbook

Purpose

- Quick reference for validating Prometheus metrics ingestion into BetterStack and troubleshooting common push issues.

Prerequisites

- `BETTERSTACK_API_KEY` (for discovery only) and a push-capable source token (`BETTERSTACK_LOCAL_SOURCE_TOKEN`).
- The application exposing `/metrics` reachable from the host or CI runner.

Quick checks

1. Confirm application metrics endpoint responds:

```bash
curl -sS -H "Authorization: Bearer $METRICS_AUTH_TOKEN" "$METRICS_URL" | head -n 20
```

2. Discover a push-capable source (read-only):

```bash
python monitoring/betterstack/find_sources.py --api-key "$BETTERSTACK_API_KEY"
```

3. Push metrics using the helper (example):

```bash
python monitoring/betterstack/local_vector_push.py \
  --metrics-url "$METRICS_URL" \
  --ingest-url "$BETTERSTACK_LOCAL_INGEST_URL" \
  --source-token "$BETTERSTACK_LOCAL_SOURCE_TOKEN" \
  --metrics-auth-token "$METRICS_AUTH_TOKEN"
```

Expected result

- On success BetterStack returns HTTP 202. The helper logs the response status and any diagnostics.

Troubleshooting

- HTTP 401/403: Verify `BETTERSTACK_LOCAL_SOURCE_TOKEN` is valid and that `BETTERSTACK_LOCAL_INGEST_URL` is the ingest endpoint (not a telemetry management URL). Rotate the token if needed.
- HTTP 400/422: Confirm the payload is Prometheus text (the helper scrapes `/metrics` and forwards raw text).
- No metrics appear in BetterStack: confirm the source host matches the discovered source and check ingestion latency windows (some backends delay visibility by seconds-minutes).
- Metrics missing labels or high-cardinality: audit instrumentation for labels that include request IDs or user IDs and remove them.

Logs and diagnostics

- Check helper logs for network errors and stack traces.
- If pushing from CI, ensure the runner has access to the ingress host and secrets are available as repository secrets.

Token rotation

- Rotate push/source tokens in BetterStack console; update local secrets and CI secrets; confirm pushes succeed after rotation.

When to escalate

- If the ingress endpoint is returning 5xx consistently, open an incident and notify SRE; provide request samples, timestamps, and helper logs.
