# Alerting & Incident Response Runbook

Purpose
- Short playbook for responding to critical alerts related to metrics, ingestion failures, webhook spikes, billing regressions, and database connectivity.

Immediate triage
1. Identify the alert source and scope (time window, affected hosts/services, relevant metrics).
2. Check dashboards and recent alert history in BetterStack (or Grafana) to confirm scope and recoverability.

Quick mitigation steps (by alert type)
- Webhook signature failure spike:
  - Temporarily throttle incoming webhook processing (rate-limit or pause worker queues).
  - Verify recent webhook payloads for format changes; check third-party provider status.
  - If malicious/spam, block offending IPs at the load balancer.

- Billing/invoice failure surge:
  - Inspect payment gateway logs and retries; check `billing_service` error counters and logs.
  - If external gateway is down, engage billing owner and consider switching to fallback gateway if configured.

- Metrics ingestion failures (push 401/403/5xx):
  - Confirm helper/collector logs show error details.
  - Verify source token validity and `BETTERSTACK_LOCAL_INGEST_URL` correctness.
  - If ingestion backend reports partial outage, follow BetterStack status and escalate to provider if SLA impacted.

- Database connectivity / high latency:
  - Check DB connection pool exhaustion, open connections, slow queries.
  - Consider scaling DB or reducing load; roll back recent deploy if correlated with deployments.

Investigation checklist
- Collect: alert name, start time, end time (if resolved), invocation samples, relevant logs and traces (Sentry/GCP/AWS logs), and run the following queries:
  - Recent error-rate by endpoint
  - Worker task failure rate
  - Ingress request rate and 5xx trend

Notification & escalation
- Page SRE/On-call via configured pager with summary, impact, and initial mitigation steps.
- If unresolved after 15 minutes, escalate to engineering lead and product owner with severity, user impact, and rollback plan.

Recovery & follow-up
- Once resolved, open a post-incident report with timeline, root cause, mitigations, and action items (token rotation, infra tweaks, alert tuning).
- Update alert thresholds or add suppressions to prevent noisy alerts during expected maintenance windows.

Runbook maintenance
- Keep playbooks brief and executable. Store contact lists and escalation paths in the repository or secure runbook storage.
