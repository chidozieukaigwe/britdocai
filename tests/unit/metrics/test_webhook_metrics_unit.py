import pytest
from prometheus_client import CollectorRegistry, Counter, generate_latest
from fastapi import HTTPException

from business_operations.api.v1.business_operations import stripe_webhook


@pytest.mark.asyncio
async def test_webhook_invalid_json_increments_metric(monkeypatch):
    registry = CollectorRegistry()
    c = Counter(
        "webhook_verification_failures_total",
        "test",
        ["provider", "reason"],
        registry=registry,
    )
    monkeypatch.setattr(
        "ocr_engine.metrics.observability_core.webhook_verification_failures_total",
        c,
    )

    class FakeRequest:
        headers = {}

        async def json(self):
            raise Exception("bad json")

    with pytest.raises(HTTPException):
        await stripe_webhook(request=FakeRequest(), processor=lambda db, p: None)

    metrics_text = generate_latest(registry).decode()
    assert (
        'webhook_verification_failures_total{provider="stripe",reason="invalid_json"} 1.0'
        in metrics_text
    )


@pytest.mark.asyncio
async def test_webhook_processing_error_increments_metric(monkeypatch):
    registry = CollectorRegistry()
    c = Counter(
        "webhook_verification_failures_total",
        "test",
        ["provider", "reason"],
        registry=registry,
    )
    monkeypatch.setattr(
        "ocr_engine.metrics.observability_core.webhook_verification_failures_total",
        c,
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

    metrics_text = generate_latest(registry).decode()
    assert (
        'webhook_verification_failures_total{provider="stripe",reason="processing_error"} 1.0'
        in metrics_text
    )
