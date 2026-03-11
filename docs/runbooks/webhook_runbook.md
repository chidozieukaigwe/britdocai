# Webhook Runbook

When the Webhooks Overview dashboard or webhook alerts trigger, follow these steps.

1. Identify scope
   - Alert name, start time, relevant Sentry issue IDs and traces.
   - Which webhook endpoints and third-party providers are affected.

2. Quick checks
   - Check third-party (e.g., Stripe) delivery logs and dashboard.
   - Inspect Sentry Issues for `webhook_service` exceptions and payload samples.

3. Immediate mitigation
   - If abuse or replay detected, block offending IPs and rotate secrets if needed.
   - If integration broken, temporarily pause processing and notify integration owner.

4. Recovery
   - Resume processing after root cause fixed; document incident and tune alerts.
