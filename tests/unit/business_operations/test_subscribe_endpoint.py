import pytest
from unittest.mock import patch, Mock, AsyncMock
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

@pytest.mark.unit
def test_subscribe_creates_subscription():
    fake_user = Mock()
    fake_user.id = "user123"
    fake_user.permissions = ["DOCUMENT_READ_OWN"]
    fake_user.role = Mock()
    fake_user.role.value = "END_USER"

    with patch('business_operations.api.v1.business_operations.get_subscription_service') as mock_dep:
        svc = Mock()
        svc.get_subscription = AsyncMock(return_value=None)
        svc.create_subscription = AsyncMock(return_value=None)
        mock_dep.return_value = svc

        with patch('business_operations.api.v1.business_operations.PermissionChecker') as pc:
            pc.return_value = lambda *args, **kwargs: fake_user
            response = client.post('/api/v1/business/subscribe?tier=starter')

            assert response.status_code == 200
            data = response.json()
            assert data['tier'] == 'starter'
            assert data['monthly_quota'] == 500

