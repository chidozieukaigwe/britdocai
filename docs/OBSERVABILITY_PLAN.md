# Observability Plan (Sentry + BetterStack)

Summary

- The codebase already contains starter integrations:
  - `MonitoringInitializer` in `src/ocr_engine/config/app_bootstrap/initializers/monitoring.py` initializes Sentry (`sentry_sdk.init`) and imports the metrics client and application metrics modules.
  - `app/main.py` exposes a `/metrics` endpoint using the metrics client when metrics are enabled.
  - Application-level metrics exist in `src/ocr_engine/metrics/` (example: `feature_gating.py`) and are referenced across code (e.g., `feature_gating_block_total`).
  - `SENTRY_DSN` and related config live in `src/ocr_engine/config/factory.py` and are read from environment or repository secrets.
  - Tests include an e2e metrics test at `tests/e2e/monitoring/test_feature_gating_metrics_e2e.py` that validates `/metrics` increments.

Goals

- Provide reliable error tracking (Sentry) with appropriate sampling and release/environment metadata.
- Expose application metrics (OpenMetrics/text) for key behaviors and system health; provide dashboards for critical billing/webhook observability.
- Add focused instrumentation at high-value points with minimal noise and measurable SLOs.
- Ensure test coverage for metrics and a smoke path for Sentry.
- Provide local run/development experience to view metrics UI (collector + Grafana optionally).

Where Sentry & metrics are injected (initial starting points)

- Logging & Sentry:
  - `MonitoringInitializer._initialize_sentry()` performs `sentry_sdk.init(...)`. This is the canonical initialization point for Sentry.
  - `MonitoringConfig.sentry_dsn` in `src/ocr_engine/config/factory.py` controls availability.
  - Modules sometimes directly import `sentry_sdk` for scoped events (e.g., `ocr_cleaner.py` uses `sentry_sdk.push_scope()` and `capture_message`).

- Metrics:
  - `MonitoringInitializer._setup_metrics()` imports the metrics client library and application metric modules (which register Counters/Gauges on import).
  - `app/main.py` exposes `/metrics` using the metrics client when `enable_metrics` is true.
  - Example metrics live at `src/ocr_engine/metrics/*` and are referenced in application code (e.g., `feature_gating_block_total`).

BetterStack integration — current state

- The project now pushes Prometheus-format metrics directly to BetterStack (ingest) for hosted metric storage and alerting. The repository contains two helper utilities under `monitoring/betterstack/`:
  - `monitoring/betterstack/find_sources.py` — helper that queries the BetterStack Telemetry API to discover push-capable sources and extract metadata (source id, host). Do not use telemetry management endpoints to create or modify production sources from local helpers.
  - `monitoring/betterstack/local_vector_push.py` — a lightweight Python helper that scrapes the app `/metrics` endpoint and POSTs the Prometheus text to a configured BetterStack ingest source. It validates that a source token is provided and will refuse to call management API endpoints.

- Notes:
  - Keep source tokens and `BETTERSTACK_API_KEY` in environment/secret stores only — do not commit them to Git.
  - The recommended local flow is to discover an existing push source with `find_sources.py`, then use `local_vector_push.py` (or reintroduce a Vector config if you need Vector-specific features).
  - Successful pushes return HTTP 202 from BetterStack. If you receive 401/403, verify the source token, host, and that you are using the ingest endpoint (not telemetry management API).

Plan: where/how to inject (implementation roadmap)

1. Stabilize initialization
   - Ensure `MonitoringInitializer` is always executed early in app startup (it is registered first in `ApplicationBootstrap`). Confirm bootstrap runs in all runtime contexts (workers, tests, CLI scripts).
   - Make Sentry initialization robust to missing DSN (already handled) and add `release` and `environment` tags sourced from `get_config()`.

2. Logging configuration
   - Keep `LoggingInitializer._setup_logging()` behavior but add structured logging correlation fields (e.g., `trace_id`, `request_id`) when available.
   - Ensure `python-json-logger` optional formatter is documented and available in production image if enable_json_logging=true.

3. Sentry usage guidelines
   - Centralize Sentry scope enrichment in middleware for web requests: attach `user_id`, `request_id`, `path`, `method`, `trace_id` where available.
   - Avoid ad-hoc `sentry_sdk.init()` elsewhere; prefer using `sentry_sdk.capture_exception()` or `capture_message()` with contextual scope.
   - Add a lightweight test that triggers a non-fatal Sentry event in CI (mock Sentry or use `SENTRY_DSN` pointing to a test project) — keep sampling low to avoid volume.

4. Metrics design
   - Keep current pattern: module-level metric declarations registered on import. Audit existing metrics and remove high-cardinality labels.
   - Identify key metrics to implement (see Criteria below). Implement counters/gauges/histograms with appropriate labels and buckets.
   - Expose `/metrics` as implemented (OpenMetrics/text). Optionally provide ASGI mount helpers for metrics exposition when useful.
   - For worker (Celery) metrics, ensure worker processes import the metrics modules during startup; consider appropriate strategies for short-lived jobs.

5. Instrumentation points (Critical Application Inflection Points)
   - Ingress/API layer: request count, latency histogram, error counters (4xx/5xx), auth failures.
   - Webhook processing: received webhook counter, signature verification failures, processing success/failure, webhook latency, idempotency/dedup events.
   - Billing flows: invoice creation rate, payment success/failure counters, retry/dunning events, invoice generation latency.
   - Feature gating: existing `feature_gating_block_total` (ensure labels are low-cardinality: tier, reason).
   - Background workers/Celery: task success/failure counters, worker queue length, task duration histograms.
   - DB/Cache: DB connection errors, query latency (if available), Redis errors.
   - Storage: object store upload/download success/failure, latency.
   - Health & startup: expose bootstrap health, metrics for boot time, last successful backup timestamp.

6. Tests and coverage
   - Existing e2e metrics test covers feature gating — expand test matrix to include:
     - A smoke test that triggers a Sentry capture (non-fatal) and asserts it was sent (for CI, mock or use test DSN and verify SDK call via HTTP mock).
   - Unit tests for metric increment functions (assert counters/gauges change). Use the metrics client's Registry (or equivalent) to isolate tests.
     - Integration/e2e tests that hit `/metrics` and validate key counters (already present).

7. Local collector / UI
   - Add a docker-compose service to run a local collector (Vector) and optionally Grafana for local exploration. Provide a minimal collector config to scrape `http://host.docker.internal:port/metrics` or target container by service name and forward to BetterStack in staging.
   - Document how to run the local collector and view dashboards in BetterStack or Grafana.

Local push example (Python helper)

If you prefer not to run Vector locally, the repository includes a lightweight Python helper that scrapes the app `/metrics` endpoint and POSTs the Prometheus text directly to a BetterStack ingest source: `monitoring/betterstack/local_vector_push.py`.

Example environment variables (do not commit these to Git):

```
# BetterStack ingest endpoint (host-specific; discovered via find_sources.py)
BETTERSTACK_LOCAL_INGEST_URL=https://<your-source-host>.betterstackdata.com/api/v1/ingest/prometheus
# Source token for the push-capable source (keep secret)
BETTERSTACK_LOCAL_SOURCE_TOKEN=<your-source-token>
# (Optional) Telemetry management API key for discovery only (keep secret)
BETTERSTACK_API_KEY=<your-telemetry-api-key>
# Metrics endpoint to scrape from the running app
METRICS_URL=http://host.docker.internal:8000/metrics
# If your metrics endpoint requires an auth header
METRICS_AUTH_TOKEN=changeme_metrics_token
```

Discover a push-capable source (safe read-only operation):

```
python monitoring/betterstack/find_sources.py --api-key "$BETTERSTACK_API_KEY"
```

Push metrics to BetterStack using the helper:

```
python monitoring/betterstack/local_vector_push.py \
  --metrics-url "$METRICS_URL" \
  --ingest-url "$BETTERSTACK_LOCAL_INGEST_URL" \
  --source-token "$BETTERSTACK_LOCAL_SOURCE_TOKEN" \
  --metrics-auth-token "$METRICS_AUTH_TOKEN"
```

Expected outcome and troubleshooting:

- A successful push returns HTTP 202. If you receive 401/403, verify the `BETTERSTACK_LOCAL_SOURCE_TOKEN` and that the `BETTERSTACK_LOCAL_INGEST_URL` is an ingest endpoint (not a telemetry management URL).
- The helper explicitly refuses to create or modify sources via management endpoints — use `find_sources.py` plus an existing source token to avoid accidental changes.
- If you need Vector features (parsing/transforms), reintroduce an approved `vector.toml` and run Vector in Docker compose, but prefer the helper for quick local validation.

8. Dashboards & Alerts
   - Create Grafana dashboards (or provide JSON templates) for:
     - Webhook health: rate, verification failures, processing latency.
     - Billing KPIs: invoices created, payments failed, payment latency.
     - Ingress: request rate/latency/error rate.
   - Set up alerting rules in your metrics backend (e.g., BetterStack) for: webhook signature failures spike, invoice failure rate above threshold, DB connectivity issues, worker failure surge.

Deliverables (short-term, 2-week roll):

- OBSERVABILITY_PLAN.md (this doc) — done.
- Audit and low-cardinality rework of existing metrics (PR).
- Add middleware to enrich Sentry scopes and add request-level metrics (PR).
- Add collector/Grafana docker-compose for local development (PR).
- Add Sentry smoke test and expand unit tests for metrics (PR).
- Add dashboard JSON templates and basic alert rules (PR).

Notes & Next actions

- Next I will commit current files (backlog/doc changes) and create a small PR task list branch if you want. Then I can implement the first PR: (a) add Sentry middleware scope enrichment and (b) add local collector + Grafana compose services.
- Confirm: do you want me to open branches and draft PRs, or implement one of the PRs directly now?
