# Billing Runbook

When the Billing Overview dashboard or billing alerts trigger, follow these steps.

1. Identify scope
   - Alert name, start time, relevant Sentry issue IDs and traces.
   - Which customers or regions are affected.

2. Quick checks
   - Check payment gateway status (external provider dashboard).
   - Inspect Sentry Issues for `billing_service` exceptions and breadcrumbs.
   - Look for spikes in `payment_attempts_total` and `payment_attempts_total{outcome="failure"}`.

3. Immediate mitigation
   - If gateway is down, pause retry loops and notify billing owner.
   - If a code regression, identify recent deploy and rollback if necessary.

4. Recovery
   - Re-enable retries with backoff once gateway recovers.
   - Create an incident postmortem and tune alert thresholds if noisy.
