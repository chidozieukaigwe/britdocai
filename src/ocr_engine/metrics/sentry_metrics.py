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
import logging
from typing import Dict, Optional

import sentry_sdk

logger = logging.getLogger(__name__)


def _attrs(attrs: Optional[Dict[str, object]]) -> Dict[str, object]:
    return attrs or {}


# feature_gating_block_total: Counter("feature_gating_block_total", labels=["tier","reason"])
def inc_feature_gating_block(tier: str, reason: str, amount: int = 1) -> None:
    try:
        sentry_sdk.metrics.count(
            "feature_gating_block_total",
            amount,
            attributes=_attrs({"tier": tier, "reason": reason}),
        )
    except Exception as e:
        # Sentry SDK in some test images may not expose the metrics API; log and continue.
        logger.debug(
            "sentry_metrics.inc_feature_gating_block: metrics.count failed",
            exc_info=True,
        )

    # Test backdoor: when running E2E in Docker the test-runner cannot monkeypatch
    # the metrics module inside the API container. To make the metric observable
    # from the tests, optionally write a small marker document to MongoDB when
    # the environment variable `E2E_METRICS_BACKDOOR` is set to "true".
    try:
        import os

        if os.environ.get("E2E_METRICS_BACKDOOR", "false").lower() == "true":
            logger.info(
                "E2E_METRICS_BACKDOOR enabled: attempting to write marker to MongoDB"
            )
            try:
                import datetime

                from pymongo import MongoClient

                mongo_uri = os.environ.get("MONGODB_URI") or os.environ.get("MONGO_URI")
                mongo_db = os.environ.get("MONGODB_DB") or os.environ.get(
                    "MONGO_DATABASE"
                )
                if mongo_uri:
                    # Synchronous insert is acceptable here; keep it best-effort.
                    client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
                    db = client[mongo_db] if mongo_db else client.get_default_database()
                    coll = db.get_collection("test_metric_calls")
                    coll.insert_one(
                        {
                            "metric": "feature_gating_block_total",
                            "tier": tier,
                            "reason": reason,
                            "amount": int(amount),
                            "ts": datetime.datetime.utcnow(),
                        }
                    )
                    logger.info(
                        "E2E_METRICS_BACKDOOR: marker written to test_metric_calls"
                    )
                else:
                    logger.warning(
                        "E2E_METRICS_BACKDOOR: no MONGODB_URI configured; skipping marker write"
                    )
            except Exception as be:
                logger.warning(f"E2E_METRICS_BACKDOOR: failed to write marker: {be}")
            # Additionally, try writing a lightweight marker to Redis which is more
            # reliable inside the test Docker network than inserting into MongoDB
            try:
                import json
                import os

                import redis

                redis_url = os.environ.get("REDIS_URL")
                if redis_url:
                    r = redis.from_url(redis_url, socket_connect_timeout=2)
                    payload = json.dumps(
                        {
                            "metric": "feature_gating_block_total",
                            "tier": tier,
                            "reason": reason,
                            "amount": int(amount),
                        }
                    )
                    # keep only recent 100 entries
                    r.rpush("test_metric_calls", payload)
                    r.ltrim("test_metric_calls", -100, -1)
                    logger.info(
                        "E2E_METRICS_BACKDOOR: marker written to Redis key test_metric_calls"
                    )
                else:
                    logger.debug(
                        "E2E_METRICS_BACKDOOR: no REDIS_URL set; skipping Redis marker"
                    )
            except Exception as re:
                logger.warning(
                    f"E2E_METRICS_BACKDOOR: failed to write Redis marker: {re}"
                )
    except Exception:
        pass


# auth_requests_total: Counter("auth_requests_total", labels=["outcome"])
def inc_auth_requests_total(outcome: str, amount: int = 1) -> None:
    sentry_sdk.metrics.count(
        "auth_requests_total", amount, attributes=_attrs({"outcome": outcome})
    )


# auth_token_creations_total: Counter("auth_token_creations_total", labels=["token_type","outcome"])
def inc_auth_token_creations_total(
    token_type: str, outcome: str, amount: int = 1
) -> None:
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
def inc_webhook_verification_failures_total(
    provider: str, reason: str, amount: int = 1
) -> None:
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
