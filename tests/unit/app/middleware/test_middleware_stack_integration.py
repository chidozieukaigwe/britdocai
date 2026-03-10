from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.datastructures import URL
from starlette.requests import Request
from starlette.responses import Response

from app.middleware.api_quota_middleware import api_quota_middleware
from app.middleware.auth_middleware import auth_middleware

pytestmark = pytest.mark.unit


class DummyUser:
    def __init__(self, id):
        self.id = id


@pytest.mark.asyncio
async def test_auth_then_api_quota_middleware_enforces_quota(monkeypatch):
    """Integration-style unit test: run `auth_middleware` then `api_quota_middleware`
    to ensure that when global auth runs before quota middleware, the quota
    reservation is attempted.
    """
    # Build a fake request with Authorization header
    req = MagicMock(spec=Request)
    req.url = URL("http://test/api/resource")
    req.scope = {}
    # Provide headers mapping used by auth_middleware
    req.headers = {"authorization": "Bearer test-token"}
    req.state = MagicMock()

    # next handlers
    async def dummy_next(request):
        return Response(status_code=200)

    # Patch token decode to return payload with sub=user-id
    # auth_middleware imports decode_jwt_token and UserService at module import time,
    # so patch the names on that module to ensure the middleware sees our fakes.
    import app.middleware.auth_middleware as auth_mod

    monkeypatch.setattr(
        auth_mod, "decode_jwt_token", lambda token: {"sub": "user-from-token"}
    )

    # Patch UserService.get_user_by_id to return a DummyUser
    class FakeUserService:
        async def get_user_by_id(self, user_id):
            return DummyUser(user_id)

    monkeypatch.setattr(auth_mod, "UserService", lambda: FakeUserService())

    # Patch SubscriptionService.check_and_reserve_api_calls to assert it is called
    with patch(
        "business_operations.services.subscription_service.SubscriptionService.check_and_reserve_api_calls",
        new_callable=AsyncMock,
    ) as mock_reserve:
        mock_reserve.return_value = {"allowed": True, "remaining": 10}
        with patch(
            "business_operations.services.usage_tracking_service.UsageTrackingService.record_api_call",
            new_callable=AsyncMock,
        ) as mock_record:
            # Run auth middleware to populate request.state.current_user
            res1 = await auth_middleware(req, dummy_next)
            # After auth_middleware, request.state.current_user should be set
            assert getattr(req.state, "current_user", None) is not None

            # Now run quota middleware which should call check_and_reserve_api_calls
            res2 = await api_quota_middleware(req, dummy_next)
            assert res2.status_code == 200
            mock_reserve.assert_awaited()
            mock_record.assert_awaited()
