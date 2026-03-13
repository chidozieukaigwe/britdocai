# Observability Metrics — Sentry-focused

Summary (updated)

- We prefer Sentry for errors, traces, and metrics. When org-level derived metrics are unavailable, use spans/transactions as a pragmatic fallback.

Key tradeoffs

- p95 (tail latency) surfaces user-impacting slowdowns that averages miss. Not tracking p95 reduces sensitivity to regressions in the tail.
- Mitigation: keep avg latency and error-rate alerts, add p90/p95 when available, and use traffic-normalized error-rate alerts.

Fallbacks when metric-derived features are not available

- Use performance (spans/discover) widgets referencing `p95(transaction.duration)`.
- Prefer project-level issue rules (error counts, transaction-frequency thresholds) over metric alerts until org features are available.

How to update dashboards

1. Edit `deploy/observability/dashboards/service_overview_dashboard.json` (or other dashboard templates) to reference spans expressions such as `p95(transaction.duration)` or the metric slugs supported by your Sentry organization.
2. Run `scripts/bootstrap_sentry_alerts.py --apply-dashboards` inside the repo `.venv` to push templates.

Verification steps

- After bootstrap, fetch live dashboard JSON in Sentry (or hard-refresh the UI) and confirm widgets render without API errors. If you see `events-stats` API errors, revert to spans-style `p95(transaction.duration)` widgets as a safe fallback.

Runbook notes

- If widgets show missing metrics or API access errors: (1) confirm the dashboard uses spans expressions as a fallback, (2) confirm any org-level features you expect are enabled in Sentry, (3) hard-refresh the Sentry UI and clear cache.

Follow-ups / backlog

- Add SLOs and metric alerts when the org-level metric features you rely on are enabled and stable.
- Consider documenting required Sentry plan/features and minimum token scopes in this repo's `README`.

Contact

- If you want, I can create the derived metric in the UI and update the dashboard templates for you; otherwise provide the metric slug and I'll patch templates programmatically.

Status

- Dashboards applied: Service Overview (dashboard id 74310), Billing Overview (73347), Webhooks Overview (73346), Ingress / API Overview (73348).
- Alerts created/updated: Auth token latency regression (452823), Ingress 5xx spike (452818), Billing failure rate spike (452819), Webhook verification failure spike (452820), Worker task failure surge (452821), Latency spike fallback (455001).

Completed

- Dashboards and project-level issue alerts have been created/updated and pushed via `scripts/bootstrap_sentry_alerts.py` (see commit history on branch `develop-prod-ready`).

Next recommended tasks

- Create SLOs and metric-based alerts (p90/p95) only once org-level metric features are available and stable.
- Integrate alert notifications with your on-call system (PagerDuty/Slack) and add escalation policies. (N/A — Email used for notifications)
- Add CI smoke tests that validate event/metric emission to Sentry.

Plan — Stabilize & Prioritize (summary)

Critical (must-have)

1. Sentry initialization hardening — Completed

- `sentry_sdk.init()` now sets `environment` and attempts to set `release` from `MonitoringConfig`, application config, or package metadata. See [src/ocr_engine/config/app_bootstrap/initializers/monitoring.py](src/ocr_engine/config/app_bootstrap/initializers/monitoring.py).

2. Audit & convert metrics — Completed

- Repo audit completed: no active `prometheus_client` usage found in `src/` (metrics are emitted via `sentry_metrics`). Legacy helpers and documentation references remain (requirements and monitoring helpers), review or remove if no longer needed.

3. Critical metrics + alerts

- Implement Sentry metrics and alert rules for:
  - Billing: invoice_created_total, payment_attempts_total (failure-rate alert)
  - Webhooks: signature verification failures
  - Ingress: 5xx rate and tail latency (p90/p95 when available)
  - Workers: task failure rate and queue backlog

4. CI smoke checks

- Add a low-volume Sentry smoke test (CI) that emits a non-fatal event to a test DSN or mocked endpoint.

Medium / Long-term

- Local developer observability stack for exploration (optional).
- Dashboard templates and short runbooks for on-call.
- Sampling/cost tuning and SLO polish once metric features and org quotas are understood.

Implementation notes

- Use `sentry_metrics` wrappers for new emits: `count`, `distribution`, `gauge`.
- Keep labels low-cardinality; aggregate by `tier`, `service`, `region` not by `user_id`.
- Centralize scope enrichment in middleware/initializer; minimize ad-hoc `push_scope()` calls.

Checklist (actionable)

- Create Sentry alert rules for billing, webhooks, ingress, and workers (UI/API/Terraform).
<!-- Repo audit completed and the actionable item removed. -->
- Add CI smoke test(s) that validate metric/event emission to Sentry.

Next action

Checklist (actionable) — status

- Create Sentry alert rules for billing, webhooks, ingress, and workers: Completed (project-level alerts and fallback latency alerts were created/updated).
- Run a repo audit and convert top-impact Prometheus emits to `sentry_metrics` wrappers: Completed (repo audit found no active `prometheus_client` usage in `src/`; remaining references are legacy helpers/docs).
- Add CI smoke test(s) that validate metric/event emission to Sentry: Completed (CI smoke steps integrated into `.github/workflows/ci-deploy.yml`, and a non-fatal test event is sent when `SENTRY_DSN` is present).
- Integrate alert notifications with on-call (PagerDuty/Slack) and add escalation policies: N/A — this project uses Email for alert notifications currently. Recommend initiating if you later migrate to PagerDuty/Slack.
- I can open a short-lived branch and start with either: (A) middleware/enrichment hardening, or (B) repo audit + PR to convert top-impact emits. Which do you prefer?
