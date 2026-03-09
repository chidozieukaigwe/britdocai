# P0 Runbooks — Minimal (DB down, webhook/payment spikes, worker backlog)

These are short, actionable runbooks for critical production incidents. Use them as the first-response checklist and expand with links to dashboards and escalation contacts.

## 1) Database Down (MongoDB)

Severity: Critical

Symptoms

- Prometheus alert: `DatabaseDown` or `ApplicationDown` with DB unreachable.
- Application errors when accessing DB; repeated 5xx responses; health ready shows DB unhealthy.

Immediate Steps

1. Verify Prometheus `up` for Mongo: `up{job="mongodb"}` or check target in Prometheus UI.
2. SSH / kubectl exec into the DB host/container and check process status and logs:

```bash
# Docker-compose
docker-compose -f docker-compose.prod.yml ps
docker-compose -f docker-compose.prod.yml logs -f test-mongodb

# Kubernetes (example)
kubectl get pods -l app=mongodb -n prod
kubectl logs <mongo-pod> -n prod
```

3. If container crashed, restart the container/pod and monitor replication health.

4. Check disk/fd/socket quotas, and available disk space on the DB host.

If degraded but running

- Check replication status (`rs.status()`), slow queries, and connection limits.
- If primary is down and replica can be elected, promote replica following your DB runbook.

Escalation

- If unable to restore within 15 minutes, page the on-call DBA and open an incident channel.

## 2) Webhook / Payment Spikes (Verification failures or payment failures)

Severity: Page

Symptoms

- Prometheus alerts: `WebhookVerificationFailuresHigh`, `PaymentFailuresSpike`.
- Increased rate of failed payments in billing logs, or Stripe webhook failures.

Immediate Steps

1. Confirm alert details and time window in Grafana/Prometheus: count and ratio of failures.
2. Inspect recent webhook request logs in the API service for signatures, IPs, and payload anomalies.

3. If signature verification failures:

- Confirm the current webhook signing secret configured in the app matches provider (Stripe/other).
- Check for recent deployments that may have rotated secrets.

4. If payment provider errors or spikes:

- Check payment provider status page (e.g., Stripe status).
- Retry idempotent operations if appropriate; mark affected invoices as `retry` in DB.

Mitigation

- Temporarily disable webhook processing (set feature flag) to stop noisy failures while investigating.
- For Stripe specifically: enable webhook replay and reprocess after fixes.

Escalation

- If >10% of payments fail for >30m, escalate to engineering lead and finance ops.

## 3) Worker Backlog / Task Failures

Severity: Page

Symptoms

- Prometheus alerts: `WorkerTaskFailureRateHigh`, `WorkerTaskDurationHigh`.
- Growing queue length, rising task failure count, or tasks timing out.

Immediate Steps

1. Inspect worker logs (Celery) for recent exceptions and traceback.

```bash
docker-compose -f docker-compose.prod.yml logs -f celery
```

2. Query Celery queue length or pending jobs (Redis/ broker) and identify slow/failing tasks.
3. If failures due to downstream dependencies (DB, storage): address those first (see DB runbook).
4. If task code is failing after recent deploy:

- Roll back the deploy to the previous stable release.
- Throttle incoming job submissions (feature flag or API rate limit).

Mitigation

- Increase worker concurrency temporarily or add worker replicas if queue backlog is due to load.
- Implement targeted retries for transient failures; avoid immediate mass retries which can worsen overload.

Escalation

- If backlog cannot be drained within 30–60 minutes, page the platform engineer on-call.

---

Keep these runbooks short and add links to dashboards, logs, and pager contacts in your incident channel.
