import pytest
from fastapi import HTTPException

from business_operations.api.v1.business_operations import stripe_webhook
from ocr_engine.metrics import sentry_metrics


@pytest.mark.asyncio
async def test_webhook_invalid_json_increments_metric(monkeypatch):
    calls = []

    def _fake_inc(provider, reason, amount=1):
        calls.append((provider, reason, amount))

    monkeypatch.setattr(
        sentry_metrics, "inc_webhook_verification_failures_total", _fake_inc
    )

    class FakeRequest:
        headers = {}

        async def json(self):
            raise Exception("bad json")

    with pytest.raises(HTTPException):
        await stripe_webhook(request=FakeRequest(), processor=lambda db, p: None)

    assert ("stripe", "invalid_json", 1) in calls


@pytest.mark.asyncio
async def test_webhook_processing_error_increments_metric(monkeypatch):
    calls = []

    def _fake_inc(provider, reason, amount=1):
        calls.append((provider, reason, amount))

    monkeypatch.setattr(
        sentry_metrics, "inc_webhook_verification_failures_total", _fake_inc
    )

    class FakeRequest:
        headers = {}

        async def json(self):
            return {"id": "evt_123"}

    async def failing_processor(db, payload):
        raise RuntimeError("boom")

    async def _get_failing_processor():
        return failing_processor

    monkeypatch.setattr(
        "business_operations.api.v1.business_operations.get_stripe_event_processor",
        _get_failing_processor,
    )

    with pytest.raises(HTTPException):
        await stripe_webhook(request=FakeRequest())

    assert ("stripe", "processing_error", 1) in calls
