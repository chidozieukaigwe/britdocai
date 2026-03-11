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
  - `MonitoringInitializer._setup_metrics()` imports the metrics wrapper and application metric modules; metrics are emitted to Sentry via `sentry_sdk.metrics`.
  - `app/main.py` no longer exposes a Prometheus `/metrics` endpoint; metrics are sent to Sentry directly.
  - Example metric wrappers live at `src/ocr_engine/metrics/sentry_metrics.py` and are referenced in application code (e.g., `inc_feature_gating_block`).

BetterStack integration — current state

- The project is migrating metrics emission to Sentry. Legacy BetterStack helpers remain for reference under `monitoring/betterstack/` but are deprecated; prefer using Sentry Metrics and the `src/ocr_engine/metrics/sentry_metrics.py` wrappers.
- `monitoring/betterstack/find_sources.py` — helper that queries the BetterStack Telemetry API to discover push-capable sources and extract metadata (source id, host). Do not use telemetry management endpoints to create or modify production sources from local helpers.
- `monitoring/betterstack/local_vector_push.py` — a lightweight Python helper that scrapes the app `/metrics` endpoint and POSTs the Prometheus text to a configured BetterStack ingest source. It validates that a source token is provided and will refuse to call management API endpoints.

- Notes:
- For backward-compatibility the `monitoring/betterstack/` helpers are still present but may be removed in a later cleanup. Do not rely on `/metrics` exposition in new code — use Sentry metrics wrappers.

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

### Observability Plan — Sentry-first

Summary

- Sentry is the consolidated observability platform for error tracking, distributed tracing, and application metrics (via Sentry Metrics). Prometheus/Grafana/BetterStack are deprecated for primary production telemetry; any remaining helpers are for local experimentation only.
- Implemented items:
  - Sentry init and monitoring bootstrap: [src/ocr_engine/config/app_bootstrap/initializers/monitoring.py](src/ocr_engine/config/app_bootstrap/initializers/monitoring.py)
  - Sentry metric wrappers: [src/ocr_engine/metrics/sentry_metrics.py](src/ocr_engine/metrics/sentry_metrics.py)
  - Sentry configuration via [src/ocr_engine/config/factory.py](src/ocr_engine/config/factory.py)

Objective

- Maximise signal from Sentry: low-cardinality, high-value metrics; structured logs correlated to traces; alerts tied to SLOs and critical business flows.

What from the old plan is still valid

- Instrumentation targets (ingress, webhooks, billing, workers, storage, DB/cache) remain relevant.
- Logging best-practices, runbooks, and alert intent remain transferable — implement these using Sentry instead of Prometheus/Grafana.

Refactor & streamlined action plan

Critical (production must-have)

1. Sentry initialization hardening

- Ensure `sentry_sdk.init()` includes `environment` and `release` and runs for API, workers, and CLI processes. See initializer above.

2. Sentry scope enrichment middleware

- Add middleware to attach `user_id`, `request_id`, `trace_id`, `path`, `method` for all HTTP requests.

3. Audit & convert metrics

- Run a repo audit to find remaining Prometheus emits and replace them with `sentry_metrics` wrappers.

4. Critical metrics + alerts

- Implement these Sentry metrics and alert rules:
  - Billing: `invoice_created_total`, `payment_attempts_total` (alert on payment failure rate threshold)
  - Webhooks: signature verification failure spike
  - Ingress: request 5xx rate, p95 latency
  - Workers: task failure rate, queue backlog

5. CI smoke checks

- Add a low-volume Sentry smoke test (mocked or test DSN) to CI to validate metric emission and non-fatal event capture.

Medium / Long-term (nice-to-have)

- Local developer observability stack (optional Vector + UI) for exploration.
- Dashboard templates and short runbooks for on-call.
- Trace → metrics correlation tuning and sampling policy to balance cost vs. signal.

Implementation notes

- Use `sentry_metrics` wrappers for all new emits: `count`, `distribution`, `gauge`.
- Keep labels low-cardinality; aggregate by `tier`, `service`, `region` rather than by `user_id`.
- Centralize scope enrichment in middleware/initializer; avoid ad-hoc `push_scope()` calls.

Checklist (next steps)

- Immediate (do now):
  - [ ] Harden Sentry init across processes
  - [ ] Add Sentry request middleware
  - [ ] Audit repo for Prometheus emits and convert
  - [ ] Add CI smoke test for Sentry metric emission
  - [ ] Create alert rules for billing, webhooks, ingress, and workers

- Follow-up:
  - [ ] Optional local collector compose profile
  - [ ] Dashboard templates + runbooks
  - [ ] Sampling/cost tuning

Next action

- I can open a short-lived branch and implement the highest priority items (Sentry middleware + repo audit and conversion). Confirm if you want me to start with the middleware or with the audit+conversion.
