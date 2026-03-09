"""Core observability metrics used across the app (webhooks, pipeline timings)."""
from prometheus_client import Counter, Histogram


# Webhook verification failures (provider, reason)
webhook_verification_failures_total = Counter(
    "webhook_verification_failures_total",
    "Count of webhook verification failures",
    ["provider", "reason"],
)


# Pipeline job durations (seconds) - label by stage (total, extraction, processing, storing)
pipeline_job_duration_seconds = Histogram(
    "pipeline_job_duration_seconds",
    "Pipeline job processing duration in seconds",
    ["stage"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1.0, 2.5, 5.0, 10.0),
)


# Billing metrics
invoice_created_total = Counter(
    "invoice_created_total",
    "Count of invoices created",
    [],
)

payment_attempts_total = Counter(
    "payment_attempts_total",
    "Count of payment attempts",
    ["outcome"],
)


# Worker / task metrics
task_success_total = Counter(
    "task_success_total",
    "Count of successful background tasks",
    ["task_name"],
)

task_failure_total = Counter(
    "task_failure_total",
    "Count of failed background tasks",
    ["task_name"],
)

task_duration_seconds = Histogram(
    "task_duration_seconds",
    "Background task duration in seconds",
    ["task_name"],
    buckets=(0.1, 0.5, 1.0, 5.0, 10.0, 30.0, 60.0),
)
