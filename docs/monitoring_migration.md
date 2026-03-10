Sentry Metrics Migration — mapping from Prometheus metrics

This document maps existing Prometheus metrics to Sentry Metrics API calls and provides example usage.

Guidelines
- Avoid high-cardinality attributes. Replace user IDs / request IDs with coarse buckets when possible.
- Histograms -> use `distribution` to capture values for percentiles.
- Counters -> use `count`.
- Gauges -> use `gauge` when a sampling/snapshot is required.
- Include `unit` for distributions/gauges when measuring time (e.g., "second").
- Use `before_send_metric` in `sentry_sdk.init()` to filter or enrich metrics centrally.

Examples (from `src/ocr_engine/metrics/sentry_metrics.py`)

- Prometheus: `feature_gating_block_total.labels(tier, reason).inc()`
  Sentry: `sentry_sdk.metrics.count("feature_gating_block_total", 1, attributes={"tier": tier, "reason": reason})`

- Prometheus: `auth_token_creation_seconds.labels(token_type).observe(value)`
  Sentry: `sentry_sdk.metrics.distribution("auth_token_creation_seconds", value, unit="second", attributes={"token_type": token_type})`

- Prometheus: `task_duration_seconds.labels(task_name).observe(value)`
  Sentry: `sentry_sdk.metrics.distribution("task_duration_seconds", value, unit="second", attributes={"task_name": task_name})`

Operational steps
1. Add `sentry_sdk` initialization (already handled in `src/ocr_engine/config/app_bootstrap/initializers/monitoring.py`).
2. Replace hot-path Prometheus emits with calls to `ocr_engine.metrics.sentry_metrics` wrappers.
3. Keep Prometheus for any local-only instrumentation if desired, but stop shipping to BetterStack.
4. Tune tracing sampling so metrics are often trace-connected for better debugging.
5. Create Alerts and Dashboards in Sentry after data appears.

Files created:
- `src/ocr_engine/metrics/sentry_metrics.py` — wrapper functions for emitting Sentry metrics.
- `docs/monitoring_migration.md` — mapping and operational notes (archived from monitoring/).

Next recommended action: run a small migration on one service/worker path (e.g., auth token creation) to validate metric ingestion and cost profile, then iterate.
