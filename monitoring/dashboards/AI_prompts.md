# BetterStack AI Prompts — britdocai

Save these prompt descriptions for creating dashboards in the BetterStack UI (use the "Create with AI" flow).

Notes:
- Use source: `britdocai-api-prod-prometheus` (source id 2287988) when selecting the data source in the UI.
- Time ranges and quick views are suggested; adjust in the UI as needed.

## Billing KPIs (prompt)
Visualize invoice and payment health using the `britdocai-api-prod-prometheus` source. Show:

- Time series "Invoices Created": PromQL `sum(rate(invoice_created_total[1h]))` (default last 24h, 1h step).
- Time series "Payment Attempts by Outcome": PromQL `sum by (outcome) (rate(payment_attempts_total[5m]))` (stacked series by `outcome`).
- Time series "Payment Failure Rate": PromQL `sum(rate(payment_attempts_total{outcome="failure"}[5m])) / sum(rate(payment_attempts_total[5m]))` (display as percentage).
- Single stat "Invoices Created - Total": metric `invoice_created_total`.
- Suggested alert: payment failure rate > 5% sustained for 10 minutes.

Quick title suggestion: "Billing KPIs — Last 24h" (quick view: last 3 hours)

## Ingress / API Overview (prompt)
Visualize authentication traffic and token latency using the `britdocai-api-prod-prometheus` source. Show:

- Time series "Auth Requests": `sum(rate(auth_requests_total[5m]))` (last 24h, 5m step).
- Time series "Auth Failures": `sum(rate(auth_requests_total{outcome="failure"}[5m]))` and failure rate as fraction of total.
- Time series "Token Creation Latency (P95)": `histogram_quantile(0.95, sum(rate(auth_token_creation_seconds_bucket[5m])) by (le))` (seconds).
- Single stat "Auth Tokens Created (total)": `auth_token_creations_total`.
- Suggested alerts: auth failure rate > 1% for 10m; token creation P95 > 1s for 5m.

Quick title suggestion: "Ingress / API Overview — Last 24h" (quick view: last 1–3 hours)

## Webhook Health (prompt)
Track webhook verification and related background task health using the `britdocai-api-prod-prometheus` source. Show:

- Time series "Webhook Verification Failures": `sum(rate(webhook_verification_failures_total[5m]))`.
- Time series "Webhook Verification Failures by Provider": `sum by (provider) (rate(webhook_verification_failures_total[5m]))`.
- Time series "Background Task Failures (webhook-related)": `sum(rate(task_failure_total{task_name=~"webhook.*"}[5m]))`.
- Time series "P95 Pipeline Job Duration (s)": `histogram_quantile(0.95, sum(rate(pipeline_job_duration_seconds_bucket[5m])) by (le))`.
- Suggested alerts: webhook failures > 5/min sustained for 10m; pipeline P95 > tuned threshold.

Quick title suggestion: "Webhook Health — Last 24h" (incident view: last 1 hour)

---
Saved by the repo automation on 2026-03-10.
