import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.unit


def test_get_api_credits_endpoint(monkeypatch):
    # Mock current user dependency to return a user with id
    user = MagicMock()
    user.id = 'user123'

    def fake_checker(*args, **kwargs):
        return user

    monkeypatch.setattr('user_management.auth.permission_checker.PermissionChecker.__call__', lambda self: lambda: user)

    # Mock SubscriptionService.get_api_credits
    with patch('business_operations.services.subscription_service.SubscriptionService.get_api_credits', new_callable=AsyncMock) as mock_get:
        mock_get.return_value = {
            "user_id": 'user123',
            "tier": 'starter',
            "billing_cycle": '2026-02',
            "monthly_api_credits": 500,
            "current_usage": 10,
            "remaining": 490
        }
        client = TestClient(app)
        response = client.get('/api/v1/business/usage/api-credits')
        assert response.status_code == 200
        data = response.json()
        assert data['user_id'] == 'user123'
        assert data['remaining'] == 490

