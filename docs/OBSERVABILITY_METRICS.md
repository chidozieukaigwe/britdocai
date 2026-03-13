# Observability Metrics — Sentry-focused

Summary

- We prefer Sentry for errors, traces, and metrics. Derived/public metrics (org-level) are ideal, but may be feature-gated.

Key tradeoffs

- p95 (tail latency) surfaces user-impacting slowdowns that averages miss. Not tracking p95 reduces sensitivity to regressions in the tail.
- Mitigation: keep avg latency and error-rate alerts, add p90 or p95 percentiles when available, and add traffic-normalized error-rate alerts.

When derived/public metrics are unavailable

- Use performance (spans/discover) widgets referencing `p95(transaction.duration)` as a pragmatic fallback.
- For alerts, use project-level issue rules based on error counts or transaction-frequency thresholds until metric alerts are enabled.

How to create a derived/public metric via Sentry UI (manual)

1. Open Sentry → Settings → Performance → Metrics or Organization → Metrics (depends on UI).
2. Create a derived metric: give a name (e.g. "Request latency (p95)"), slug (e.g. `request_latency_p95_ms`), unit `millisecond`, operation `p95(transaction.duration)`, and mark public if needed.
3. Wait a few minutes for ingestion/visibility, then update dashboard templates to reference the metric slug.

How to update dashboards

1. Edit `deploy/observability/dashboards/ingress_dashboard.json` or `service_overview_dashboard.json` to replace `p95(transaction.duration)` with the metric slug (e.g. `request_latency_p95_ms`) in `fields`/`aggregates`/`columns`.
2. Run `scripts/bootstrap_sentry_alerts.py --apply-dashboards` inside the repo `.venv` to push the updated templates.

Verification steps

- After bootstrap, fetch live dashboard JSON in Sentry (or hard-refresh the UI) and confirm widgets reference the metric slug or the `p95(...)` spans expression.
- If widgets show API errors (400) referencing `events-stats`, revert to spans-style p95 or create the derived metric in the UI.

Runbook notes

- If you see missing metric errors in dashboards: (1) confirm derived metric exists, (2) confirm org token has appropriate scopes, (3) hard-refresh Sentry UI and clear cache, (4) as fallback use spans-style `p95(transaction.duration)`.

Follow-ups / backlog

- Add SLOs and metric alerts once derived metrics are available.
- Consider documenting required Sentry plan/features and minimum token scopes in this repo's `README`.

Contact

- If you want, I can create the derived metric in the UI and update the dashboard templates for you; otherwise provide the metric slug and I'll patch templates programmatically.

Status

- Dashboards applied: Service Overview (dashboard id 74310), Billing Overview (73347), Webhooks Overview (73346), Ingress / API Overview (73348).
- Alerts created/updated: Auth token latency regression (452823), Ingress 5xx spike (452818), Billing failure rate spike (452819), Webhook verification failure spike (452820), Worker task failure surge (452821), Latency spike fallback (455001).

Completed

- Dashboards and project-level issue alerts have been created/updated and pushed via `scripts/bootstrap_sentry_alerts.py` (see commit history on branch `develop-prod-ready`).

Next recommended tasks

- Enable derived/public metrics (Sentry UI or plan) for precise latency SLOs and metric alerts.
- Create SLOs and metric-based alerts (p90/p95) once derived metrics are available.
- Integrate alert notifications with your on-call system (PagerDuty/Slack) and add escalation policies.
- Add CI smoke tests that validate event/metric emission to Sentry.
