# Observability Plan (Sentry + Prometheus)

Summary

- The codebase already contains starter integrations:
  - `MonitoringInitializer` in `src/ocr_engine/config/app_bootstrap/initializers/monitoring.py` initializes Sentry (`sentry_sdk.init`) and imports `prometheus_client` and application metrics modules.
  - `app/main.py` exposes a `/metrics` endpoint using `prometheus_client.generate_latest()` when metrics are enabled.
  - Application-level metrics exist in `src/ocr_engine/metrics/` (example: `feature_gating.py`) and are referenced across code (e.g., `feature_gating_block_total`).
  - `SENTRY_DSN` and related config live in `src/ocr_engine/config/factory.py` and are read from environment or repository secrets.
  - Tests include an e2e metrics test at `tests/e2e/monitoring/test_feature_gating_metrics_e2e.py` that validates `/metrics` increments.

Goals

- Provide reliable error tracking (Sentry) with appropriate sampling and release/environment metadata.
- Expose Prometheus metrics for key application behaviors and system health; provide dashboards for critical billing/webhook observability.
- Add focused instrumentation at high-value points with minimal noise and measurable SLOs.
- Ensure test coverage for metrics and a smoke path for Sentry.
- Provide local run/development experience to view metrics UI (Prometheus + Grafana optionally).

Where Sentry & Prometheus are injected (initial starting points)

- Logging & Sentry:
  - `MonitoringInitializer._initialize_sentry()` performs `sentry_sdk.init(...)`. This is the canonical initialization point for Sentry.
  - `MonitoringConfig.sentry_dsn` in `src/ocr_engine/config/factory.py` controls availability.
  - Modules sometimes directly import `sentry_sdk` for scoped events (e.g., `ocr_cleaner.py` uses `sentry_sdk.push_scope()` and `capture_message`).

- Prometheus metrics:
  - `MonitoringInitializer._setup_metrics()` imports `prometheus_client` and application metric modules (which register Counters/Gauges on import).
  - `app/main.py` exposes `/metrics` using `prometheus_client.generate_latest()` when `enable_metrics` is true.
  - Example metrics live at `src/ocr_engine/metrics/*` and are referenced in application code (e.g., `feature_gating_block_total`).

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

4. Prometheus metrics design
   - Keep current pattern: module-level metric declarations registered on import. Audit existing metrics and remove high-cardinality labels.
   - Identify key metrics to implement (see Criteria below). Implement counters/gauges/histograms with appropriate labels and buckets.
   - Expose `/metrics` as implemented. Optionally provide `prometheus_client.make_asgi_app()` and mount directly (but current `generate_latest()` approach is acceptable).
   - For worker (Celery) metrics, ensure worker processes import the metrics modules during startup so counters are shared (Prometheus client is process-local; use pushgateway for short-lived jobs if necessary).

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
     - Unit tests for metric increment functions (assert counters/gauges change). Use `prometheus_client.Registry` to isolate tests.
     - Integration/e2e tests that hit `/metrics` and validate key counters (already present).

7. Local Prometheus / UI
   - Add a docker-compose service in `docker-compose.yml` or `docker-compose.dev.yml` to run `prometheus` and optionally `grafana` for local exploration. Provide a minimal `prometheus.yml` scrape config to scrape `http://host.docker.internal:port/metrics` or target container by service name.
   - Document how to run `docker compose up prometheus grafana` locally to view dashboards.

8. Dashboards & Alerts
   - Create Grafana dashboards (or provide JSON templates) for:
     - Webhook health: rate, verification failures, processing latency.
     - Billing KPIs: invoices created, payments failed, payment latency.
     - Ingress: request rate/latency/error rate.
   - Set up alerting rules (Prometheus Alertmanager) for: webhook signature failures spike, invoice failure rate above threshold, DB connectivity issues, worker failure surge.

Deliverables (short-term, 2-week roll):

- OBSERVABILITY_PLAN.md (this doc) — done.
- Audit and low-cardinality rework of existing metrics (PR).
- Add middleware to enrich Sentry scopes and add request-level metrics (PR).
- Add Prometheus/Grafana docker-compose for local development (PR).
- Add Sentry smoke test and expand unit tests for metrics (PR).
- Add dashboard JSON templates and basic alert rules (PR).

Notes & Next actions

- Next I will commit current files (backlog/doc changes) and create a small PR task list branch if you want. Then I can implement the first PR: (a) add Sentry middleware scope enrichment and (b) add local Prometheus + Grafana compose services.
- Confirm: do you want me to open branches and draft PRs, or implement one of the PRs directly now? 
