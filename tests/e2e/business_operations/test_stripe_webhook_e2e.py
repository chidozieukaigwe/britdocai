import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_stripe_webhook_processor_invoked(
    test_mongodb_client, initialize_infrastructure
):
    """Verify the stripe webhook route delegates to the configured processor."""
    from business_operations.api.v1 import business_operations as bo

    calls = []

    async def fake_processor(db, payload):
        calls.append((db, payload))

    # Replace the provider so the route will await and receive our fake processor
    async def _provider():
        return fake_processor

    bo.get_stripe_event_processor = _provider

    class DummyRequest:
        def __init__(self, payload, headers=None):
            self._payload = payload
            self.headers = headers or {}

        async def json(self):
            return self._payload

        async def body(self):
            import json

            return json.dumps(self._payload).encode("utf-8")

    payload = {"type": "test.event", "data": {"foo": "bar"}}
    req = DummyRequest(payload)

    # Call route function directly
    resp = await bo.stripe_webhook(req)
    assert resp.get("status") == "ok"
    assert len(calls) == 1
    assert calls[0][1] == payload
