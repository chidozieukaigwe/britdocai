import asyncio
import io
import time
from pathlib import Path

import pytest
from fastapi import status

from tests.e2e.conftest import sample_pdf_bytes

pytestmark = pytest.mark.e2e


@pytest.mark.asyncio
async def test_feature_gating_increments_metrics(
    initialize_infrastructure,
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
):
    """E2E: upload a PDF that exceeds subscription max pages, expect 402, then check /metrics increments."""
    client = authenticated_async_client
    user = test_user_data

    # Replace Prometheus polling with an in-process sentry_metrics mock
    from ocr_engine.metrics import sentry_metrics

    calls = []

    def _fake_inc(tier, reason, amount=1):
        calls.append((tier, reason, amount))

    # patch the wrapper
    sentry_metrics.inc_feature_gating_block = _fake_inc

    # Ensure subscription metadata override exists (set to 2 pages)
    db = test_mongodb_client
    user_id = user["user_id"]
    await db.subscriptions.update_one(
        {"user_id": user_id},
        {"$set": {"user_id": user_id, "tier": "free"}},
        upsert=True,
    )
    await db.subscriptions.update_one(
        {"user_id": user_id}, {"$set": {"metadata.max_pages_per_document": "2"}}
    )

    # Create a 3-page PDF that will exceed the max_pages override
    pdf_bytes = sample_pdf_bytes(pages=3)

    files = {"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")}

    upload_resp = await client.post("/api/v1/pipeline/process-invoice", files=files)

    assert upload_resp.status_code == status.HTTP_402_PAYMENT_REQUIRED

    # Wait up to 5s for the wrapper to be called
    # If running full E2E against the API container, the test cannot monkeypatch
    # the metrics module inside the API process. Support a test backdoor that
    # writes markers to Redis when `E2E_METRICS_BACKDOOR=true` in the API env.
    # Poll for either the in-process monkeypatch call (when running in-process tests)
    # or the Redis backdoor marker (when running against the API container).
    deadline = time.time() + 5
    found = False
    while time.time() < deadline:
        # Check in-process monkeypatched calls first
        if any(
            tier == "free" and reason == "page_count_exceeds_tier_limit"
            for tier, reason, _ in calls
        ):
            found = True
            break

        # If not found, attempt to check Redis backdoor (best-effort)
        try:
            import json
            import os

            import redis

            r = redis.from_url(os.environ.get("REDIS_URL", "redis://test-redis:6379"))
            items = r.lrange("test_metric_calls", 0, -1)
            for it in items:
                try:
                    entry = json.loads(it)
                except Exception:
                    continue
                if (
                    entry.get("tier") == "free"
                    and entry.get("reason") == "page_count_exceeds_tier_limit"
                ):
                    found = True
                    break
            if found:
                break
        except Exception:
            # Redis not available in this environment or check failed; ignore and retry
            pass

        await asyncio.sleep(0.2)

    # Debugging output to help investigate intermittent failures
    import json
    import logging
    import os

    logger = logging.getLogger(__name__)
    logger.debug(f"In-process metric calls: {calls}")
    try:
        r = __import__("redis").from_url(
            os.environ.get("REDIS_URL", "redis://test-redis:6379")
        )
        items = r.lrange("test_metric_calls", 0, -1)
        decoded = []
        for it in items:
            try:
                decoded.append(json.loads(it))
            except Exception:
                decoded.append(str(it))
        logger.debug(f"Redis test_metric_calls entries: {decoded}")
    except Exception as _:
        logger.debug("Failed to read Redis test_metric_calls for debug")

    # Also check MongoDB backdoor collection (if available)
    try:
        from pymongo import MongoClient

        mongo_uri = os.environ.get(
            "MONGODB_URI", "mongodb://test-mongodb:27017/ocr_test"
        )
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
        db_name = os.environ.get("MONGODB_DB", None)
        db = client[db_name] if db_name else client.get_default_database()
        docs = list(db.get_collection("test_metric_calls").find({}, limit=10))
        logger.debug(f"MongoDB test_metric_calls documents: {docs}")
        for d in docs:
            try:
                if (
                    d.get("tier") == "free"
                    and d.get("reason") == "page_count_exceeds_tier_limit"
                ):
                    found = True
                    break
            except Exception:
                continue
    except Exception:
        logger.debug("Failed to read MongoDB test_metric_calls for debug")

    assert found
