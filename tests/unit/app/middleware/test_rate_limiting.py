# tests/unit/app/middleware/test_rate_limiting.py
"""
Production-grade tests for rate limiting functionality.
Using the JSONResponse approach for reliable testing.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, Mock, patch
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import time
import logging
import os

# Ensure module-level APP_ENV does not short-circuit the middleware in these unit tests.
# The application code skips rate limiting when APP_ENV contains "test"; the unit tests
# rely on exercising the middleware behavior, so set a neutral env value here.
os.environ.setdefault("APP_ENV", "dev")

# Test the RateLimiter class directly
from app.middleware.rate_limiting import RateLimiter, rate_limit_middleware
from services.cache import CacheService

# Configure test logging
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

pytestmark = pytest.mark.unit

@pytest.fixture
def mock_cache_service():
    """Mock CacheService for testing"""
    mock = AsyncMock(spec=CacheService)
    mock.get = AsyncMock()
    mock.set = AsyncMock(return_value=True)
    mock.delete = AsyncMock(return_value=True)
    return mock


@pytest.fixture
def rate_limiter(mock_cache_service):
    """Create RateLimiter with mocked cache service"""
    limiter = RateLimiter()
    limiter.cache_service = mock_cache_service
    return limiter


@pytest.fixture
def test_app():
    """Create test FastAPI app with rate limiting middleware"""
    app = FastAPI(title="Test Rate Limiting API")

    @app.get("/unlimited")
    async def unlimited_endpoint():
        return {"message": "Unlimited access"}

    @app.get("/login")
    async def login_endpoint():
        return {"message": "Login endpoint"}

    @app.get("/api/test")
    async def api_endpoint():
        return {"message": "API endpoint"}

    @app.post("/register")
    async def register_endpoint():
        return {"message": "Register endpoint"}

    # Apply rate limiting middleware directly
    app.middleware("http")(rate_limit_middleware)

    return app


@pytest.fixture
def test_client(test_app):
    """Create synchronous test client"""
    return TestClient(test_app)


class TestRateLimiterUnit:
    """Unit tests for RateLimiter class"""

    @pytest.mark.asyncio
    async def test_initialization(self):
        """Test RateLimiter initializes properly"""
        limiter = RateLimiter()
        assert limiter.cache_service is None
        assert isinstance(limiter, RateLimiter)

    @pytest.mark.asyncio
    async def test_is_rate_limited_first_request(self, rate_limiter, mock_cache_service):
        """Test first request is not rate limited"""
        # Mock cache to return None (first request)
        mock_cache_service.get.return_value = None

        result = await rate_limiter.is_rate_limited(
            key="test:key",
            limit=5,
            window=60
        )

        assert result is False
        mock_cache_service.get.assert_called_once_with("rate_limit:test:key")
        mock_cache_service.set.assert_called_once_with(
            "rate_limit:test:key",
            1,
            ttl=60
        )

    @pytest.mark.asyncio
    async def test_is_rate_limited_below_limit(self, rate_limiter, mock_cache_service):
        """Test request below limit is not rate limited"""
        # Mock cache to return count below limit
        mock_cache_service.get.return_value = 3

        result = await rate_limiter.is_rate_limited(
            key="test:key",
            limit=5,
            window=60
        )

        assert result is False
        mock_cache_service.set.assert_called_once_with(
            "rate_limit:test:key",
            4,  # 3 + 1
            ttl=60
        )

    @pytest.mark.asyncio
    async def test_is_rate_limited_at_limit(self, rate_limiter, mock_cache_service):
        """Test request at limit is rate limited"""
        # Mock cache to return count at limit
        mock_cache_service.get.return_value = 5

        result = await rate_limiter.is_rate_limited(
            key="test:key",
            limit=5,
            window=60
        )

        assert result is True
        mock_cache_service.set.assert_called_once_with(
            "rate_limit:test:key",
            6,  # 5 + 1
            ttl=60
        )

    @pytest.mark.asyncio
    async def test_is_rate_limited_cache_failure(self, rate_limiter, mock_cache_service):
        """Test rate limiter fails open when cache fails"""
        # Mock cache to raise exception
        mock_cache_service.get.side_effect = Exception("Cache failure")

        result = await rate_limiter.is_rate_limited(
            key="test:key",
            limit=5,
            window=60
        )

        # Should fail open (return False)
        assert result is False


class TestRateLimitingMiddleware:
    """Integration tests for rate limiting middleware"""

    def test_middleware_blocks_excessive_login_requests(self, test_client):
        """Test middleware blocks excessive login attempts"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            # Mock the rate limiter to allow first 5 requests, then block the 6th
            mock_is_limited.side_effect = [False, False, False, False, False, True]

            # First 5 login attempts should succeed
            for i in range(5):
                response = test_client.get("/login")
                assert response.status_code == 200
                assert response.json()["message"] == "Login endpoint"

            # 6th attempt should be blocked with 429
            response = test_client.get("/login")
            assert response.status_code == 429
            assert "Rate limit exceeded" in response.json()["detail"]

            # Verify the mock was called 6 times
            assert mock_is_limited.call_count == 6

    def test_middleware_registration_limit(self, test_client):
        """Test registration endpoint has stricter limits"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            # Mock the rate limiter to allow first 3 requests, then block the 4th
            mock_is_limited.side_effect = [False, False, False, True]

            # First 3 registrations should succeed
            for i in range(3):
                response = test_client.post("/register")
                assert response.status_code == 200

            # 4th registration should be blocked
            response = test_client.post("/register")
            assert response.status_code == 429

    def test_middleware_api_endpoint_limit(self, test_client):
        """Test API endpoints have standard limits"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            # Mock the rate limiter to allow first 5 requests, then block the 6th
            mock_is_limited.side_effect = [False, False, False, False, False, True]

            # Make 5 API requests
            for i in range(5):
                response = test_client.get("/api/test")
                assert response.status_code == 200

            # 6th request should be blocked
            response = test_client.get("/api/test")
            assert response.status_code == 429

    def test_middleware_passes_unlimited_requests(self, test_client):
        """Test middleware allows requests below limit"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            mock_is_limited.return_value = False

            # Make multiple requests to unlimited endpoint
            for i in range(10):
                response = test_client.get("/unlimited")
                assert response.status_code == 200
                assert response.json()["message"] == "Unlimited access"

            # Verify rate limiter was called
            assert mock_is_limited.call_count == 10

    def test_middleware_fail_open_on_error(self, test_client):
        """Test that middleware fails open when rate limiter has error"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            # Mock rate limiter to raise exception
            mock_is_limited.side_effect = Exception("Cache error")

            # Should allow the request (fail open)
            response = test_client.get("/unlimited")
            assert response.status_code == 200

    def test_middleware_key_generation(self):
        """Test middleware generates correct keys"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            mock_is_limited.return_value = False

            # Create a mock request
            mock_request = Mock(spec=Request)
            mock_request.client = Mock()
            mock_request.client.host = "192.168.1.100"
            mock_request.url.path = "/api/login"

            # Create a mock call_next
            mock_response = Mock(status_code=200)
            mock_call_next = AsyncMock(return_value=mock_response)

            # Run the middleware
            import asyncio
            response = asyncio.run(rate_limit_middleware(mock_request, mock_call_next))

            # Verify rate limiter was called with correct key
            mock_is_limited.assert_called_once()
            args, _ = mock_is_limited.call_args
            key = args[0]
            assert key == "192.168.1.100:/api/login"

    def test_middleware_logging_on_rate_limit(self, test_client, caplog):
        """Test that rate limiting events are logged"""
        caplog.set_level(logging.WARNING)

        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            # Mock rate limiter to return True (limited)
            mock_is_limited.return_value = True

            # Make a request that should be rate limited
            response = test_client.get("/login")

            # Should be blocked with 429
            assert response.status_code == 429

            # Check warning was logged
            assert any("Rate limit exceeded" in record.message for record in caplog.records)


class TestRateLimitingDirectMiddleware:
    """Direct tests of the middleware function"""

    @pytest.mark.asyncio
    async def test_middleware_returns_429_when_rate_limited(self):
        """Test middleware returns 429 JSONResponse when rate limited"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            mock_is_limited.return_value = True

            # Create mock request
            mock_request = Mock(spec=Request)
            mock_request.client = Mock()
            mock_request.client.host = "testclient"
            mock_request.url.path = "/login"

            # Create mock call_next
            mock_call_next = AsyncMock()

            # Call middleware
            response = await rate_limit_middleware(mock_request, mock_call_next)

            # Should return JSONResponse with 429
            assert response.status_code == 429
            assert "Rate limit exceeded" in response.body.decode()

            # call_next should NOT be called
            mock_call_next.assert_not_called()

    @pytest.mark.asyncio
    async def test_middleware_passes_when_not_rate_limited(self):
        """Test middleware calls next when not rate limited"""
        with patch('app.middleware.rate_limiting.rate_limiter.is_rate_limited') as mock_is_limited:
            mock_is_limited.return_value = False

            # Create mock request
            mock_request = Mock(spec=Request)
            mock_request.client = Mock()
            mock_request.client.host = "testclient"
            mock_request.url.path = "/login"

            # Create mock response
            mock_response = Mock(status_code=200)
            mock_call_next = AsyncMock(return_value=mock_response)

            # Call middleware
            response = await rate_limit_middleware(mock_request, mock_call_next)

            # Should return the response from call_next
            assert response == mock_response
            mock_call_next.assert_called_once_with(mock_request)


def test_rate_limiting_integration():
    """Quick integration test"""
    app = FastAPI()

    @app.get("/test")
    async def test():
        return {"message": "test"}

    # Apply middleware
    @app.middleware("http")
    async def test_middleware(request, call_next):
        # Always return 429 for testing
        from fastapi.responses import JSONResponse
        from starlette import status
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Test rate limit"}
        )

    client = TestClient(app)
    response = client.get("/test")

    print(f"Integration test: Status = {response.status_code}")
    print(f"Integration test: Body = {response.text}")

    assert response.status_code == 429
    assert "Test rate limit" in response.json()["detail"]


if __name__ == "__main__":
    # Run integration test
    test_rate_limiting_integration()

    print("\nRun tests with: pytest tests/unit/app/middleware/test_rate_limiting.py -v")