import pytest
import asyncio
from unittest.mock import patch, Mock, AsyncMock

from business_operations.api.v1.business_operations import subscribe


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

        # Call the route function directly to avoid FastAPI app/middleware startup
        async def run():
            result = await subscribe(tier='starter', current_user=fake_user, subscription_service=svc)
            return result

        res = asyncio.get_event_loop().run_until_complete(run())
        assert isinstance(res, dict)
        assert res['tier'] == 'starter'
        assert res['monthly_quota'] == 500
