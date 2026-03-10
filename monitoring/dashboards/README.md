# BetterStack Dashboards

This folder contains minimal dashboard templates (JSON) intended for import into BetterStack (or similar metric dashboard UIs). Each file is a small, editable template showing queries and panels for common observability areas: Webhook health, Billing KPIs, and Ingress (API) metrics.

Usage

- Edit queries/metric names to match the metrics you export (metric names are examples).
- Import the JSON into the BetterStack dashboard UI (or your dashboarding tool) using the import/upload feature.
- Customize time ranges, panel types, and thresholds as needed.

Warnings

- These are templates / examples only. Adjust metric names and labels to match the instrumentation in `src/ocr_engine/metrics/`.
- Do not embed secrets in dashboards. Alert rules that trigger webhooks or paging should reference secure runbooks and contact lists.
