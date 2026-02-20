import os
import json
import pytest
import asyncio
from types import SimpleNamespace
from httpx import AsyncClient
import time
import hmac
import hashlib

try:
    from tests.integration.conftest import get_test_client  # reuse existing test bootstrap helpers
except Exception:
    get_test_client = None

pytestmark = pytest.mark.integration


def _build_stripe_signature_header(payload_bytes: bytes, secret: str) -> str:
    timestamp = str(int(time.time()))
    signed_payload = timestamp.encode() + b"." + payload_bytes
    sig = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


async def _make_test_client():
    # Prefer project helper if available
    if get_test_client is not None:
        try:
            client = await get_test_client()
            if hasattr(client, "app"):
                return client
            try:
                await client.aclose()
            except Exception:
                pass
        except Exception:
            pass

    # Fallback to in-process client
    from app.main import app
    return AsyncClient(app=app, base_url="http://test")


@pytest.mark.asyncio
async def test_stripe_webhook_double_post_integration():
    """E2E: Post the same signed Stripe invoice.payment_succeeded event twice and
    assert that only one payment_attempt is created (idempotency by tx id).
    """
    client = await _make_test_client()

    # Create a draft invoice in the test DB with known invoice_number
    invoice_number = "INT-DOUBLE-001"
    user_id = "test-user-double"

    db = None
    if hasattr(client, 'app'):
        db = getattr(client.app.state, '_test_db', None)
    if db is None and hasattr(client, 'state'):
        db = getattr(client.state, '_test_db', None)

    if db is None:
        # As a last resort try infrastructure registry or motor client
        try:
            from ocr_engine.config.infrastructure.registry import infrastructure_registry
            db = infrastructure_registry.get('mongodb_database')
        except Exception:
            from motor.motor_asyncio import AsyncIOMotorClient
            mongodb_uri = os.getenv('MONGODB_URI', 'mongodb://test-mongodb:27017')
            mongodb_db = os.getenv('MONGODB_DB', 'ocr_test')
            client_m = AsyncIOMotorClient(mongodb_uri)
            db = client_m[mongodb_db]

    # Ensure clean state
    try:
        if hasattr(db, 'billing_invoices') and hasattr(db.billing_invoices, 'delete_many'):
            await db.billing_invoices.delete_many({'invoice_number': invoice_number})
    except Exception:
        pass

    await db.billing_invoices.insert_one({
        'invoice_number': invoice_number,
        'user_id': user_id,
        'status': 'due',
        'payment_attempts': [],
        'total_amount': 10.0,
    })

    payload = {
        'type': 'invoice.payment_succeeded',
        'data': {
            'object': {
                'id': 'evt_double_1',
                'number': invoice_number,
                'metadata': {'invoice_number': invoice_number, 'user_id': user_id},
            }
        }
    }

    payload_bytes = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    webhook_secret = os.getenv('STRIPE_WEBHOOK_SECRET')
    if webhook_secret:
        headers['Stripe-Signature'] = _build_stripe_signature_header(payload_bytes, webhook_secret)

    # Ensure the application's dependency provider returns our test DB instance
    from unittest.mock import patch
    with patch('ocr_engine.config.dependencies.get_database_service', return_value=SimpleNamespace(database=db)):
        res1 = await client.post('/api/v1/business/webhooks/stripe', content=payload_bytes, headers=headers)
        assert res1.status_code == 200

        res2 = await client.post('/api/v1/business/webhooks/stripe', content=payload_bytes, headers=headers)
        assert res2.status_code == 200

    inv = await db.billing_invoices.find_one({'invoice_number': invoice_number})
    attempts = inv.get('payment_attempts', [])
    assert len(attempts) == 1
    assert attempts[0]['transaction_id'] in ('evt_double_1', 'payment_intent')
