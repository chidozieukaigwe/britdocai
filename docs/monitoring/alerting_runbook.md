# Alerting & Incident Response Runbook (Sentry-first)

Purpose

- Short, actionable playbook for responding to critical alerts related to telemetry, webhook spikes, billing regressions, and database connectivity. This runbook assumes Sentry is the primary telemetry source (errors, traces, and Sentry Metrics).

Immediate triage

1. Identify the alert source and scope (time window, affected hosts/services, relevant Sentry issues/alerts, and sample traces).
2. Check Sentry Issues, Performance (traces), and Alerts to confirm scope and determine whether an immediate mitigation is required. See the Sentry observability guide: [docs/OBSERVABILITY_METRICS.md](docs/OBSERVABILITY_METRICS.md).

Quick mitigation steps (by alert type)

- Webhook signature failure spike:
  - Temporarily throttle incoming webhook processing (rate-limit or pause worker queues).
  - Inspect recent request events and traces in Sentry for common failure signatures; examine example payloads attached to traces or logs.
  - If malicious/spam, block offending IPs at the load balancer and add temporary exclusion rules.

- Billing/invoice failure surge:
  - Inspect Sentry events and breadcrumbs from `billing_service` to find recurring exceptions or gateway errors. Check payment gateway logs and retries.
  - If external gateway is down, engage billing owner and consider using a fallback gateway if configured.

- Telemetry ingestion or metric anomalies:
  - Check Sentry Metric ingestion and recent access errors in any collector logs. For legacy BetterStack helpers in local experiments, verify their logs and tokens.
  - If ingestion endpoint (collector) is failing, collect its logs and redeploy/rollback as needed.

- Database connectivity / high latency:
  - Check Sentry Performance traces for slow DB calls and identify slow operations or hotspots.
  - Check connection pool usage, open connections, and slow query logs. Consider scaling DB or reducing load; roll back recent deploy if correlated.

Investigation checklist

- Collect: alert name, start time, end time (if resolved), invocation samples, relevant Sentry event IDs and trace IDs, and related logs.
- Useful queries:
  - Recent error-rate by endpoint (Sentry Issues + releases)
  - Worker task failure rate and recent trace samples
  - Ingress request rate and 5xx trend (use Sentry Metrics or synthetic checks)

Notification & escalation

- Notify SRE/On-call via the configured Email distribution with summary, impact, and initial mitigation steps. (PagerDuty/Slack integrations are currently N/A; Email is used for notifications.)
- If unresolved after 15 minutes, escalate via Email to the engineering lead and product owner with severity, user impact, and rollback plan.

Recovery & follow-up

- Once resolved, open a post-incident report with timeline, root cause, mitigations, and action items (token rotation, infra tweaks, alert tuning). Link related Sentry issues and traces.
- Update alert thresholds to reduce noise and add suppression windows for expected maintenance.

Runbook maintenance

- Keep playbooks brief and executable. Store contact lists and escalation paths in the repository or secure runbook storage. Reference the Sentry observability guide for prioritized follow-ups: [docs/OBSERVABILITY_METRICS.md](docs/OBSERVABILITY_METRICS.md).

Runbooks (detailed per-alert)

- Billing runbook: [docs/runbooks/billing_runbook.md](docs/runbooks/billing_runbook.md)
- Webhook runbook: [docs/runbooks/webhook_runbook.md](docs/runbooks/webhook_runbook.md)
- Ingress runbook: [docs/runbooks/ingress_runbook.md](docs/runbooks/ingress_runbook.md)
