from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.datastructures import URL
from starlette.requests import Request
from starlette.responses import Response

from app.middleware.api_quota_middleware import api_quota_middleware

pytestmark = pytest.mark.unit


class DummyUser:
    def __init__(self, id):
        self.id = id


@pytest.mark.asyncio
async def test_api_quota_allowed(monkeypatch):
    req = MagicMock(spec=Request)
    req.url = URL("http://test/api/resource")
    req.state = MagicMock()
    req.state.current_user = DummyUser("user1")

    async def dummy_next(request):
        return Response(status_code=200)

    with patch(
        "business_operations.services.subscription_service.SubscriptionService.check_and_reserve_api_calls",
        new_callable=AsyncMock,
    ) as mock_reserve:
        mock_reserve.return_value = {"allowed": True, "remaining": 10}
        with patch(
            "business_operations.services.usage_tracking_service.UsageTrackingService.record_api_call",
            new_callable=AsyncMock,
        ) as mock_record:
            res = await api_quota_middleware(req, dummy_next)
            assert res.status_code == 200
            mock_record.assert_awaited()


@pytest.mark.asyncio
async def test_api_quota_hard_limit(monkeypatch):
    req = MagicMock(spec=Request)
    req.url = URL("http://test/api/resource")
    req.state = MagicMock()
    req.state.current_user = DummyUser("user1")

    async def dummy_next(request):
        return Response(status_code=200)

    with patch(
        "business_operations.services.subscription_service.SubscriptionService.check_and_reserve_api_calls",
        new_callable=AsyncMock,
    ) as mock_reserve:
        mock_reserve.return_value = {"allowed": False}
        monkeypatch.setenv("API_OVERAGE_POLICY", "hard_limit")
        res = await api_quota_middleware(req, dummy_next)
        assert res.status_code == 429


@pytest.mark.asyncio
async def test_api_quota_allow_overage(monkeypatch):
    req = MagicMock(spec=Request)
    req.url = URL("http://test/api/resource")
    req.state = MagicMock()
    req.state.current_user = DummyUser("user1")

    async def dummy_next(request):
        return Response(status_code=200)

    with patch(
        "business_operations.services.subscription_service.SubscriptionService.check_and_reserve_api_calls",
        new_callable=AsyncMock,
    ) as mock_reserve:
        mock_reserve.return_value = {"allowed": False}
        monkeypatch.setenv("API_OVERAGE_POLICY", "allow_overage")
        with patch(
            "business_operations.services.usage_tracking_service.UsageTrackingService.record_api_call",
            new_callable=AsyncMock,
        ) as mock_record:
            res = await api_quota_middleware(req, dummy_next)
            assert res.status_code == 200
            mock_record.assert_awaited()
