"""Sentry metrics wrappers for existing Prometheus-style metrics.

This module provides simple functions to emit Sentry Metrics for the
Prometheus metrics enumerated in `monitoring/metrics_audit.csv`.

Usage:
    import sentry_sdk
    from ocr_engine.metrics import sentry_metrics

    sentry_sdk.init(dsn=..., ...)  # App already initializes Sentry
    sentry_metrics.inc_feature_gating_block(tier="free", reason="opt_out")

Notes:
- Uses `sentry_sdk.metrics.count`, `gauge`, and `distribution` APIs.
- Keep attributes low-cardinality; audit labels before emitting in production.
"""
from typing import Optional, Dict

import sentry_sdk


def _attrs(attrs: Optional[Dict[str, object]]) -> Dict[str, object]:
    return attrs or {}


# feature_gating_block_total: Counter("feature_gating_block_total", labels=["tier","reason"])
def inc_feature_gating_block(tier: str, reason: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "feature_gating_block_total",
        amount,
        attributes=_attrs({"tier": tier, "reason": reason}),
    )


# auth_requests_total: Counter("auth_requests_total", labels=["outcome"])
def inc_auth_requests_total(outcome: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "auth_requests_total", amount, attributes=_attrs({"outcome": outcome})
    )


# auth_token_creations_total: Counter("auth_token_creations_total", labels=["token_type","outcome"])
def inc_auth_token_creations_total(token_type: str, outcome: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "auth_token_creations_total",
        amount,
        attributes=_attrs({"token_type": token_type, "outcome": outcome}),
    )


# auth_token_creation_seconds: Histogram -> use distribution
def record_auth_token_creation_seconds(token_type: str, seconds: float) -> None:
    sentry_sdk.metrics.distribution(
        "auth_token_creation_seconds",
        float(seconds),
        unit="second",
        attributes=_attrs({"token_type": token_type}),
    )


# webhook_verification_failures_total: Counter("webhook_verification_failures_total", labels=["provider","reason"])
def inc_webhook_verification_failures_total(provider: str, reason: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "webhook_verification_failures_total",
        amount,
        attributes=_attrs({"provider": provider, "reason": reason}),
    )


# pipeline_job_duration_seconds: Histogram -> distribution (label: stage)
def record_pipeline_job_duration_seconds(stage: str, seconds: float) -> None:
    sentry_sdk.metrics.distribution(
        "pipeline_job_duration_seconds",
        float(seconds),
        unit="second",
        attributes=_attrs({"stage": stage}),
    )


# invoice_created_total: Counter()
def inc_invoice_created_total(amount: int = 1) -> None:
    sentry_sdk.metrics.count("invoice_created_total", amount)


# payment_attempts_total: Counter(labels=["outcome"]) 
def inc_payment_attempts_total(outcome: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "payment_attempts_total", amount, attributes=_attrs({"outcome": outcome})
    )


# task_success_total / task_failure_total: Counters labeled by task_name
def inc_task_success_total(task_name: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "task_success_total", amount, attributes=_attrs({"task_name": task_name})
    )


def inc_task_failure_total(task_name: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "task_failure_total", amount, attributes=_attrs({"task_name": task_name})
    )


# task_duration_seconds: Histogram -> distribution labeled by task_name
def record_task_duration_seconds(task_name: str, seconds: float) -> None:
    sentry_sdk.metrics.distribution(
        "task_duration_seconds",
        float(seconds),
        unit="second",
        attributes=_attrs({"task_name": task_name}),
    )
