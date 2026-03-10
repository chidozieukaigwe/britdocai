# BetterStack AI Prompts — britdocai

Save these prompt descriptions for creating dashboards in the BetterStack UI (use the "Create with AI" flow).

Notes:
- Use source: `britdocai-api-prod-prometheus` (source id 2287988) when selecting the data source in the UI.
- Time ranges and quick views are suggested; adjust in the UI as needed.

## Billing KPIs (prompt)
Visualize invoice and payment health using Sentry Metrics (or your metrics backend). Suggested mappings:

- Time series "Invoices Created": Sentry metric `invoice_created_total` (use count over 1h windows).
- Time series "Payment Attempts by Outcome": Sentry metric `payment_attempts_total` with attribute `outcome` (group by attribute).
- Time series "Payment Failure Rate": compute failure fraction from `payment_attempts_total` where `outcome=failure` over total attempts.
- Single stat "Invoices Created - Total": Sentry metric `invoice_created_total` (total count).
- Suggested alert: payment failure rate > 5% sustained for 10 minutes.

Quick title suggestion: "Billing KPIs — Last 24h" (quick view: last 3 hours)

## Ingress / API Overview (prompt)
Visualize authentication traffic and token latency using Sentry Metrics. Suggested mappings:

- Time series "Auth Requests": Sentry metric `auth_requests_total` (count over 5m windows).
- Time series "Auth Failures": Sentry metric `auth_requests_total` with attribute `outcome=failure`.
- Time series "Token Creation Latency (P95)": Sentry distribution metric `auth_token_creation_seconds` (query P95).
- Single stat "Auth Tokens Created (total)": Sentry metric `auth_token_creations_total`.
- Suggested alerts: auth failure rate > 1% for 10m; token creation P95 > 1s for 5m.

Quick title suggestion: "Ingress / API Overview — Last 24h" (quick view: last 1–3 hours)

## Webhook Health (prompt)
Track webhook verification and related background task health using Sentry Metrics. Suggested mappings:

- Time series "Webhook Verification Failures": Sentry metric `webhook_verification_failures_total` (count over 5m windows).
- Time series "Webhook Verification Failures by Provider": Sentry metric `webhook_verification_failures_total` grouped by attribute `provider`.
- Time series "Background Task Failures (webhook-related)": Sentry metric `task_failure_total` with attribute `task_name` (filter `webhook.*`).
- Time series "P95 Pipeline Job Duration (s)": Sentry distribution metric `pipeline_job_duration_seconds` (query P95).
- Suggested alerts: webhook failures > 5/min sustained for 10m; pipeline P95 > tuned threshold.

Quick title suggestion: "Webhook Health — Last 24h" (incident view: last 1 hour)

---
Saved by the repo automation on 2026-03-10.
