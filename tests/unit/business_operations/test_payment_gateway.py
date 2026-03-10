import importlib
import sys
from types import SimpleNamespace

import pytest

from business_operations.services.payment_gateway import (PaymentGateway,
                                                          get_default_gateway)
from business_operations.services.stripe_gateway import StripeGateway

pytestmark = pytest.mark.unit


@pytest.fixture
def fake_stripe(monkeypatch):
    """Install a minimal stripe module that captures PaymentIntent.create kwargs."""

    def _install(status="succeeded", intent_id="pi_test"):
        captured_kwargs = {}

        def create(**kwargs):
            captured_kwargs.update(kwargs)
            return SimpleNamespace(status=status, id=intent_id)

        stripe_module = SimpleNamespace(
            PaymentIntent=SimpleNamespace(create=create), api_key=None
        )
        monkeypatch.setitem(sys.modules, "stripe", stripe_module)
        return captured_kwargs

    yield _install
    sys.modules.pop("stripe", None)


def test_stripe_charge_success(fake_stripe):
    captured = fake_stripe(status="succeeded", intent_id="pi_success")
    gateway = StripeGateway(api_key="sk_test_123")

    result = gateway.charge(
        "user-1",
        12.34,
        currency="GBP",
        payment_method="pm_test",
        customer_id="cus_123",
        metadata={"invoice_number": "INV-1"},
        idempotency_key="idem_1",
    )

    assert result == {"success": True, "transaction_id": "pi_success", "error": None}
    assert captured["amount"] == 1234  # pence conversion
    assert captured["currency"] == "gbp"
    assert captured["metadata"] == {"user_id": "user-1", "invoice_number": "INV-1"}
    assert captured["payment_method"] == "pm_test"
    assert captured["customer"] == "cus_123"
    assert captured["idempotency_key"] == "idem_1"
    assert captured.get("confirm") is True


def test_stripe_charge_unexpected_status(fake_stripe):
    fake_stripe(status="processing", intent_id="pi_processing")
    gateway = StripeGateway(api_key="sk_test_123")

    result = gateway.charge("user-2", 5.0, currency="GBP")

    assert result == {
        "success": False,
        "transaction_id": "pi_processing",
        "error": "unexpected_status:processing",
    }


def test_stripe_charge_missing_api_key(monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    sys.modules.pop("stripe", None)

    gateway = StripeGateway(api_key=None)
    result = gateway.charge("user-3", 1.0)

    assert result == {
        "success": False,
        "transaction_id": None,
        "error": "stripe-sdk-not-available",
    }


def test_stripe_charge_invalid_amount(fake_stripe):
    fake_stripe(status="succeeded", intent_id="pi_invalid")
    gateway = StripeGateway(api_key="sk_test_123")

    result = gateway.charge("user-4", 0)

    assert result == {
        "success": False,
        "transaction_id": None,
        "error": "invalid-amount",
    }


def test_get_default_gateway_prefers_stripe(monkeypatch, fake_stripe):
    captured = fake_stripe(status="succeeded", intent_id="pi_default")
    monkeypatch.setenv("PAYMENT_GATEWAY", "stripe")
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_default")

    import business_operations.services.payment_gateway as pg

    pg = importlib.reload(pg)
    gateway = pg.get_default_gateway()

    assert isinstance(gateway, StripeGateway)
    res = gateway.charge("user-x", 1.0)
    assert res["success"] is True
    assert "idempotency_key" in captured


def test_get_default_gateway_fallback(monkeypatch):
    monkeypatch.setenv("PAYMENT_GATEWAY", "placeholder")
    import business_operations.services.payment_gateway as pg

    pg = importlib.reload(pg)
    gateway = pg.get_default_gateway()

    assert isinstance(gateway, pg.PaymentGateway)


def test_stripe_metadata_merge(fake_stripe):
    """Ensure metadata passed to charge() is merged with user_id and preserved."""
    captured = fake_stripe(status="succeeded", intent_id="pi_meta")
    gateway = StripeGateway(api_key="sk_test_meta")

    res = gateway.charge(
        "user-merge",
        2.5,
        currency="GBP",
        metadata={"plan": "starter", "note": "test"},
    )

    assert res == {"success": True, "transaction_id": "pi_meta", "error": None}
    # metadata should include the provided keys and the user_id inserted by the gateway
    assert captured["metadata"]["plan"] == "starter"
    assert captured["metadata"]["note"] == "test"
    assert captured["metadata"]["user_id"] == "user-merge"
