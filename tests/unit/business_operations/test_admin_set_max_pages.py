import asyncio
import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from business_operations.api.v1 import admin_billing
from business_operations.api.v1.admin_billing import SetMaxPagesRequest


def test_validate_max_pages_ok():
    req = SetMaxPagesRequest(user_id="u1", max_pages_per_document=10)
    # should not raise
    req.validate_max_pages()


def test_validate_max_pages_invalid_string():
    req = SetMaxPagesRequest(user_id="u1", max_pages_per_document="abc")
    with pytest.raises(ValueError):
        req.validate_max_pages()


def test_validate_max_pages_out_of_range():
    req = SetMaxPagesRequest(user_id="u1", max_pages_per_document=0)
    with pytest.raises(ValueError):
        req.validate_max_pages()


@pytest.mark.asyncio
async def test_admin_set_subscription_max_pages_token_and_validation(monkeypatch):
    # Arrange: set internal token and prepare TestClient
    os.environ["INTERNAL_API_TOKEN"] = "testtoken123"

    # Patch SubscriptionService to avoid DB calls
    called = {}

    async def fake_update_subscription(
        self, user_id, tier, monthly_quota, monthly_api_credits, metadata=None
    ):
        called["args"] = dict(user_id=user_id, tier=tier, metadata=metadata)
        return {}

    def fake_get_db(self):
        class FakeColl:
            async def find_one(self, *a, **k):
                return {
                    "user_id": "u1",
                    "tier": "free",
                    "monthly_quota_documents": 100,
                    "monthly_api_credits": 100,
                    "metadata": {},
                }

            async def insert_one(self, *a, **k):
                return None

        return type(
            "DB", (), {"subscriptions": FakeColl(), "billing_audit": FakeColl()}
        )()

    monkeypatch.setattr(
        "business_operations.api.v1.admin_billing.SubscriptionService.update_subscription",
        fake_update_subscription,
        raising=False,
    )
    monkeypatch.setattr(
        "business_operations.api.v1.admin_billing.SubscriptionService._get_db",
        fake_get_db,
        raising=False,
    )

    client = TestClient(app)

    # Act: call endpoint with correct header
    resp = client.post(
        "/api/v1/business/internal/subscription/metadata/max-pages",
        json={"user_id": "u1", "max_pages_per_document": 5},
        headers={"X-INTERNAL-TOKEN": "testtoken123"},
    )

    # Assert
    assert resp.status_code == 200
    assert resp.json().get("max_pages_per_document") == 5


def test_admin_set_subscription_missing_token_forbidden(monkeypatch):
    # Ensure token is set so endpoint enforces it
    os.environ["INTERNAL_API_TOKEN"] = "sometoken"
    client = TestClient(app)
    resp = client.post(
        "/api/v1/business/internal/subscription/metadata/max-pages",
        json={"user_id": "u1", "max_pages_per_document": 5},
    )
    assert resp.status_code == 403
