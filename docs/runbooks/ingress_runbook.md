# Ingress / API Runbook

When the Ingress dashboard or ingress/5xx alerts trigger, follow these steps.

1. Identify scope
   - Alert name, start time, affected endpoints, releases, and sample traces.

2. Quick checks
   - Check Sentry Issues for top exceptions causing 5xx.
   - Validate recent deploys and pod/instance health.

3. Immediate mitigation
   - If a faulty deploy, roll back to the previous release.
   - If resource exhaustion, scale replicas or investigate DB/third-party latency.

4. Recovery
   - Monitor dashboards for normalization; perform post-incident review and tune alerts.
