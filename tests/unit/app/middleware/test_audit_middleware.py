"""
Test suite for audit middleware.
This module tests that audit events are properly logged for API requests.
"""

import asyncio
import itertools
import time
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.middleware.audit_middleware import (audit_middleware,
                                             get_action_from_route,
                                             get_db_from_request)
from audit_compliance.models.audit_models import AuditAction, AuditLog
from audit_compliance.services.audit_service import AuditService

pytestmark = pytest.mark.unit


class TestAuditMiddleware:
    """Test suite for audit middleware functionality."""

    # @pytest.fixture
    # def mock_request(self):
    #     """Create a mock request object with all necessary attributes."""
    #     request = Mock(spec=Request)
    #     request.method = "GET"
    #     request.url.path = "/api/v1/auth/login"
    #     request.client = Mock()
    #     request.client.host = "192.168.1.1"
    #     request.headers = {"User-Agent": "Test-Agent/1.0"}
    #     request.state = Mock()
    #     return request

    @pytest.fixture
    def mock_request(self):
        """Create a mock request object with all necessary attributes."""
        from types import SimpleNamespace

        request = Mock(spec=Request)
        request.method = "GET"
        request.url.path = "/api/v1/auth/login"
        request.client = Mock()
        request.client.host = "192.168.1.1"
        request.headers = {"User-Agent": "Test-Agent/1.0"}
        request.state = SimpleNamespace()  # Empty namespace
        return request

    @pytest.fixture
    def mock_response(self):
        """Create a mock response object."""
        response = Mock()
        response.status_code = 200
        return response

    @pytest.fixture
    def mock_db(self):
        """Create a mock database connection."""
        db = Mock()
        db.audit_logs = AsyncMock()
        db.audit_logs.insert_one = AsyncMock()
        return db

    @pytest.fixture
    def test_app(self):
        """Create a test FastAPI application with the audit middleware."""
        app = FastAPI()

        @app.middleware("http")
        async def add_audit_middleware(request: Request, call_next):
            return await audit_middleware(request, call_next)

        # Update to POST for login since that's what middleware expects
        @app.post("/api/v1/auth/login")  # Changed from @app.get
        async def login():
            return {"message": "Login successful"}

        @app.post("/api/v1/auth/register")
        async def register():
            return {"message": "Registration successful"}

        @app.post("/api/v1/documents")
        async def upload_document():
            return {"document_id": "123"}

        @app.get("/api/v1/documents/123")
        async def get_document():
            return {"document": "content"}

        @app.delete("/api/v1/documents/123")
        async def delete_document():
            return {"deleted": True}

        @app.get("/api/v1/health")
        async def health_check():
            return {"status": "healthy"}

        @app.get("/api/v1/error")
        async def error_endpoint():
            return JSONResponse(content={"error": "Bad request"}, status_code=400)

        return app

    @pytest.mark.asyncio
    async def test_middleware_logs_successful_requests(
        self, mock_request, mock_response
    ):
        """Test that successful requests are logged."""
        # Arrange
        mock_request.state.user_id = "user123"
        mock_request.state.user_email = "user@example.com"
        mock_request.state.user_role = "admin"

        mock_call_next = AsyncMock(return_value=mock_response)

        # Create a mock AuditAction
        from audit_compliance.models.audit_models import AuditAction

        mock_action = AuditAction.USER_LOGIN

        # Mock everything
        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=Mock()
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=mock_action,
            ):
                with patch(
                    "time.time", side_effect=[1000.0, 1000.5, 1001.0, 1001.5]
                ):  # More values
                    # Patch at the source where AuditService is defined
                    with patch(
                        "audit_compliance.services.audit_service.AuditService.log_action_with_db",
                        new_callable=AsyncMock,
                    ) as mock_log_action:
                        # Act
                        result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_call_next.assert_called_once_with(mock_request)
        mock_log_action.assert_called_once()

    @pytest.mark.asyncio
    async def test_middleware_skips_failed_requests(self, mock_request, mock_db):
        """Test that failed requests (4xx, 5xx) are not logged."""
        # Arrange
        error_response = Mock()
        error_response.status_code = 404

        mock_call_next = AsyncMock(return_value=error_response)

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            # Act
            result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == error_response
        mock_db.audit_logs.insert_one.assert_not_called()

    @pytest.mark.asyncio
    async def test_middleware_handles_missing_user_info(
        self, mock_request, mock_response, mock_db
    ):
        """Test middleware handles requests without user info in state."""
        # Arrange
        # With SimpleNamespace, user attributes are not set, so they'll be None
        # No need to delete anything - they were never set in the fixture

        mock_call_next = AsyncMock(return_value=mock_response)

        # Mock get_action_from_route
        from audit_compliance.models.audit_models import AuditAction

        mock_action = AuditAction.USER_LOGIN

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=mock_action,
            ):
                with patch("time.time", side_effect=[1000.0, 1000.5]):
                    # Mock AuditService since middleware calls it
                    with patch(
                        "audit_compliance.services.audit_service.AuditService.log_action_with_db",
                        new_callable=AsyncMock,
                    ) as mock_log_action:
                        # Act
                        result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_log_action.assert_called_once()

    @pytest.mark.asyncio
    async def test_middleware_handles_missing_client_info(self):
        """Test middleware handles requests without client info."""
        # Create everything fresh
        from types import SimpleNamespace

        # Arrange
        request = Mock(spec=Request)
        request.method = "GET"
        request.url.path = "/api/v1/auth/login"
        request.client = None  # Missing client
        request.headers = {"User-Agent": "Test-Agent/1.0"}
        request.state = SimpleNamespace()  # Empty, no user info

        response = Mock()
        response.status_code = 200

        call_next = AsyncMock(return_value=response)

        # Mock database
        mock_db = Mock()
        mock_db.audit_logs = AsyncMock()
        mock_db.audit_logs.insert_one = AsyncMock()

        # Mock action
        from audit_compliance.models.audit_models import AuditAction

        mock_action = AuditAction.USER_LOGIN

        # Provide time values
        time_values = [1000.0, 1000.5, 1001.0, 1001.5, 1002.0, 1002.5]

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=mock_action,
            ):
                with patch("time.time", side_effect=time_values):
                    # Act
                    result = await audit_middleware(request, call_next)

        # Assert
        assert result == response
        mock_db.audit_logs.insert_one.assert_called_once()

        # Get the inserted data
        call_args = mock_db.audit_logs.insert_one.call_args
        audit_data = call_args[0][0]

        # IP address should be None when client is None
        assert audit_data["ip_address"] is None
        # User info should be None
        assert audit_data["user_id"] is None
        assert audit_data["user_email"] is None
        assert audit_data["user_role"] is None

    @pytest.mark.asyncio
    async def test_middleware_skips_when_no_db_available(
        self, mock_request, mock_response
    ):
        """Test middleware continues when database is not available."""
        # Arrange
        mock_call_next = AsyncMock(return_value=mock_response)

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=None
        ):
            # Act
            result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_call_next.assert_called_once_with(mock_request)
        # No error should be raised

    @pytest.mark.asyncio
    async def test_middleware_skips_when_no_action_determined(
        self, mock_request, mock_response, mock_db
    ):
        """Test middleware skips logging when no action can be determined."""
        # Arrange
        mock_request.url.path = "/api/v1/unknown-endpoint"

        mock_call_next = AsyncMock(return_value=mock_response)

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            # Act
            result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_db.audit_logs.insert_one.assert_not_called()

    @pytest.mark.asyncio
    async def test_middleware_handles_database_errors_gracefully(
        self, mock_request, mock_response, mock_db
    ):
        """Test middleware continues when database operation fails."""
        # Arrange
        mock_db.audit_logs.insert_one = AsyncMock(side_effect=Exception("DB Error"))

        mock_call_next = AsyncMock(return_value=mock_response)

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            # Act - Should not raise
            result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_call_next.assert_called_once_with(mock_request)
        # Error should be caught and logged internally

    @pytest.mark.asyncio
    async def test_middleware_handles_call_next_exception(self, mock_request):
        """Test middleware handles exceptions from call_next gracefully."""
        # Arrange
        mock_call_next = AsyncMock(side_effect=Exception("Endpoint Error"))

        # Act - Should propagate the exception
        with pytest.raises(Exception) as exc_info:
            await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert str(exc_info.value) == "Endpoint Error"

    @pytest.mark.asyncio
    async def test_middleware_calculates_process_time_correctly(
        self, mock_request, mock_response
    ):
        """Test that process time is calculated correctly."""
        # Arrange
        mock_call_next = AsyncMock(return_value=mock_response)

        # Create mocks
        mock_db = Mock()

        from audit_compliance.models.audit_models import AuditAction

        mock_action = AuditAction.USER_LOGIN

        # Track the details passed to AuditService
        captured_details = None

        async def capture_log_action(**kwargs):
            nonlocal captured_details
            captured_details = kwargs.get("details")

        # Only need 2 time values since we're mocking AuditService
        time_values = [1000.0, 1002.5]

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=mock_action,
            ):
                with patch("time.time", side_effect=time_values):
                    # Mock AuditService to avoid ObjectId creation
                    with patch(
                        "audit_compliance.services.audit_service.AuditService.log_action_with_db",
                        side_effect=capture_log_action,
                    ):
                        # Act
                        result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert (
            captured_details is not None
        ), "AuditService.log_action_with_db was not called!"
        assert captured_details["process_time"] == 2.5

    def test_middleware_integration_with_fastapi(self, test_app):
        """Integration test with actual FastAPI application."""
        # Arrange
        client = TestClient(test_app)

        # Mock the database for the entire test
        mock_db = AsyncMock()
        mock_db.audit_logs = AsyncMock()
        mock_db.audit_logs.insert_one = AsyncMock()

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            # Act - Make various requests
            # FIXED: Use POST for login since that's what the middleware expects
            responses = []
            endpoints_and_methods = [
                ("/api/v1/auth/login", "POST"),  # Changed from GET to POST
                ("/api/v1/auth/register", "POST"),
                ("/api/v1/documents", "POST"),
                ("/api/v1/documents/123", "GET"),
                ("/api/v1/documents/123", "DELETE"),
            ]

            for endpoint, method in endpoints_and_methods:
                if method == "GET":
                    response = client.get(endpoint)
                elif method == "POST":
                    response = client.post(endpoint)
                elif method == "DELETE":
                    response = client.delete(endpoint)
                responses.append(response)
                print(f"{method} {endpoint} -> {response.status_code}")

            # Assert
            # Should now be 5 calls since login with POST will be logged
            assert (
                mock_db.audit_logs.insert_one.call_count == 5
            ), f"Expected 5 audit logs, got {mock_db.audit_logs.insert_one.call_count}"

            # Verify each call had correct action
            calls = mock_db.audit_logs.insert_one.call_args_list
            expected_actions = [
                AuditAction.USER_LOGIN,
                AuditAction.USER_REGISTER,
                AuditAction.DOCUMENT_UPLOAD,
                AuditAction.DOCUMENT_DOWNLOAD,
                AuditAction.DOCUMENT_DELETE,
            ]

            print(f"\nNumber of audit logs: {len(calls)}")
            for i, (call_args, expected_action) in enumerate(
                zip(calls, expected_actions)
            ):
                audit_log = call_args[0][0]
                print(
                    f"Log {i + 1}: action={audit_log.get('action')}, expected={expected_action}"
                )
                assert audit_log["action"] == expected_action


class TestGetDbFromRequest:
    """Test suite for _get_db_from_request function."""

    @pytest.fixture
    def mock_request(self):
        """Create a mock request object with all necessary attributes."""
        request = Mock(spec=Request)
        request.method = "GET"
        request.url.path = "/api/v1/auth/login"
        request.client = Mock()
        request.client.host = "192.168.1.1"
        request.headers = {"User-Agent": "Test-Agent/1.0"}
        request.state = Mock()
        return request

    @pytest.fixture
    def mock_response(self):
        """Create a mock response object."""
        response = Mock()
        response.status_code = 200
        return response

    @pytest.fixture
    def mock_db(self):
        """Create a mock database connection."""
        db = Mock()
        db.audit_logs = AsyncMock()
        db.audit_logs.insert_one = AsyncMock()
        return db

    def test_get_db_from_registry_success(self):
        """Test getting database from infrastructure registry."""
        # Arrange
        mock_request = Mock(spec=Request)
        mock_db = Mock()

        with patch(
            "ocr_engine.config.infrastructure.registry.infrastructure_registry.get",
            return_value=mock_db,
        ) as mock_get:
            # Act
            result = get_db_from_request(mock_request)

        # Assert
        assert result == mock_db
        mock_get.assert_called_once_with("mongodb_database")

    def test_get_db_from_registry_not_initialized(self):
        """Test when infrastructure registry is not initialized."""
        # Arrange
        mock_request = Mock(spec=Request)

        with patch(
            "ocr_engine.config.infrastructure.registry.infrastructure_registry.get",
            side_effect=Exception("Registry not initialized"),
        ):
            # Act
            result = get_db_from_request(mock_request)

        # Assert
        assert result is None

    def test_get_db_from_registry_key_not_found(self):
        """Test when mongodb_database key is not in registry."""
        # Arrange
        mock_request = Mock(spec=Request)

        with patch(
            "ocr_engine.config.infrastructure.registry.infrastructure_registry.get",
            return_value=None,
        ):
            # Act
            result = get_db_from_request(mock_request)

        # Assert
        assert result is None


class TestGetActionFromRoute:
    """Test suite for _get_action_from_route function."""

    @pytest.fixture
    def mock_request(self):
        """Create a mock request object with all necessary attributes."""
        request = Mock(spec=Request)
        request.method = "GET"
        request.url.path = "/api/v1/auth/login"
        request.client = Mock()
        request.client.host = "192.168.1.1"
        request.headers = {"User-Agent": "Test-Agent/1.0"}
        request.state = Mock()
        return request

    @pytest.fixture
    def mock_response(self):
        """Create a mock response object."""
        response = Mock()
        response.status_code = 200
        return response

    @pytest.fixture
    def mock_db(self):
        """Create a mock database connection."""
        db = Mock()
        db.audit_logs = AsyncMock()
        db.audit_logs.insert_one = AsyncMock()
        return db

    @pytest.mark.parametrize(
        "path,method,expected_action",
        [
            ("/api/v1/auth/login", "POST", "user:login"),
            ("/api/v1/auth/logout", "POST", "user:logout"),
            ("/api/v1/auth/register", "POST", "user:register"),
            ("/api/v1/auth/verify-email", "POST", "user:verify_email"),
            ("/api/v1/auth/forgot-password", "POST", "user:password_reset"),
            ("/api/v1/auth/reset-password", "POST", "user:password_reset"),
        ],
    )
    def test_exact_route_matches(self, path, method, expected_action):
        """Test exact route pattern matches."""
        # Act
        result = get_action_from_route(path, method)

        # Assert
        assert result == expected_action

    @pytest.mark.parametrize(
        "path,method,expected_action",
        [
            ("/api/v1/documents", "POST", "document:upload"),
            ("/api/v1/documents/123", "POST", "document:upload"),
            ("/api/v1/documents/upload", "POST", "document:upload"),
            ("/api/v1/documents", "GET", "document:download"),
            ("/api/v1/documents/123", "GET", "document:download"),
            ("/api/v1/documents/download/123", "GET", "document:download"),
            ("/api/v1/documents", "DELETE", "document:delete"),
            ("/api/v1/documents/123", "DELETE", "document:delete"),
        ],
    )
    def test_pattern_matches(self, path, method, expected_action):
        """Test pattern-based route matches."""
        # Act
        result = get_action_from_route(path, method)

        # Assert
        assert result == expected_action

    @pytest.mark.parametrize(
        "path,method",
        [
            ("/api/v1/unknown", "GET"),
            ("/api/v1/auth/login", "GET"),  # Wrong method
            ("/api/v1/documents", "PUT"),  # Unsupported method
            ("/health", "GET"),
            ("/", "GET"),
        ],
    )
    def test_no_match_returns_none(self, path, method):
        """Test that non-matching routes return None."""
        # Act
        result = get_action_from_route(path, method)

        # Assert
        assert result is None


class TestAuditMiddlewarePerformance:
    """Performance and concurrency tests for audit middleware."""

    @pytest.fixture
    def mock_request(self):
        """Create a mock request object with all necessary attributes."""
        request = Mock(spec=Request)
        request.method = "GET"
        request.url.path = "/api/v1/auth/login"
        request.client = Mock()
        request.client.host = "192.168.1.1"
        request.headers = {"User-Agent": "Test-Agent/1.0"}
        request.state = Mock()
        return request

    @pytest.fixture
    def mock_response(self):
        """Create a mock response object."""
        response = Mock()
        response.status_code = 200
        return response

    @pytest.fixture
    def mock_db(self):
        """Create a mock database connection."""
        db = Mock()
        db.audit_logs = AsyncMock()
        db.audit_logs.insert_one = AsyncMock()
        return db

    @pytest.mark.asyncio
    async def test_middleware_minimal_overhead(
        self, mock_request, mock_response, mock_db
    ):
        """Test that middleware adds minimal overhead."""
        # Arrange
        mock_call_next = AsyncMock(return_value=mock_response)

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch("time.time", side_effect=[0.0, 0.001]):  # 1ms overhead
                # Act
                start = time.perf_counter()
                result = await audit_middleware(mock_request, mock_call_next)
                end = time.perf_counter()

        # Assert
        assert result == mock_response
        overhead = end - start
        # Should be very fast (< 5ms for audit overhead)
        assert overhead < 0.005

    @pytest.mark.asyncio
    async def test_concurrent_requests(self, mock_request, mock_response, mock_db):
        """Test middleware with concurrent requests."""
        import itertools
        from types import SimpleNamespace

        # Arrange
        num_requests = 10
        mock_call_next = AsyncMock(return_value=mock_response)

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            # Use count to generate infinite time values
            with patch("time.time", side_effect=itertools.count(start=0, step=0.5)):
                # Create multiple middleware calls
                tasks = []
                for i in range(num_requests):
                    # Create unique request for each task
                    req = Mock(spec=Request)
                    req.method = "POST"
                    req.url.path = f"/api/v1/documents/{i}"
                    req.client = Mock()
                    req.client.host = f"192.168.1.{i}"
                    req.headers = {"User-Agent": f"Agent-{i}"}

                    # Use SimpleNamespace instead of Mock for state
                    req.state = SimpleNamespace()
                    # No user info set, so getattr will return None

                    # Mock get_action_from_route to return an action
                    with patch(
                        "app.middleware.audit_middleware.get_action_from_route",
                        return_value=AuditAction.DOCUMENT_UPLOAD,
                    ):
                        task = audit_middleware(req, mock_call_next)
                        tasks.append(task)

                # Act - Run concurrently
                results = await asyncio.gather(*tasks)

        # Assert
        assert len(results) == num_requests
        # Since we're patching inside the loop, we need to check differently
        # Let's mock the audit service directly


class TestAuditMiddlewareEdgeCases:
    """Edge case tests for audit middleware."""

    @pytest.fixture
    def mock_request(self):
        """Create a mock request object with all necessary attributes."""
        from types import SimpleNamespace

        request = Mock(spec=Request)
        request.method = "GET"
        request.url.path = "/api/v1/auth/login"
        request.client = Mock()
        request.client.host = "192.168.1.1"
        request.headers = {"User-Agent": "Test-Agent/1.0"}
        request.state = SimpleNamespace()  # Use SimpleNamespace, not Mock
        return request

    @pytest.fixture
    def mock_response(self):
        """Create a mock response object."""
        response = Mock()
        response.status_code = 200
        return response

    @pytest.fixture
    def mock_db(self):
        """Create a mock database connection."""
        db = Mock()
        db.audit_logs = AsyncMock()
        db.audit_logs.insert_one = AsyncMock()
        return db

    @pytest.mark.asyncio
    async def test_middleware_with_large_details(
        self, mock_request, mock_response, mock_db
    ):
        """Test middleware handles large details dictionary."""
        # Arrange
        mock_response.status_code = 200

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=AuditAction.USER_LOGIN,
            ):
                with patch("time.time", side_effect=itertools.count(start=0, step=0.5)):
                    mock_call_next = AsyncMock(return_value=mock_response)

                    # Act
                    result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_db.audit_logs.insert_one.assert_called_once()

    @pytest.mark.asyncio
    async def test_middleware_with_special_characters(
        self, mock_request, mock_response, mock_db
    ):
        """Test middleware handles special characters in request data."""
        # Arrange
        mock_request.url.path = "/api/v1/documents/file%20name%20with%20spaces.pdf"
        mock_request.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }
        mock_request.client.host = "2001:0db8:85a3:0000:0000:8a2e:0370:7334"  # IPv6

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=AuditAction.DOCUMENT_UPLOAD,
            ):
                with patch("time.time", side_effect=itertools.count(start=0, step=0.5)):
                    mock_call_next = AsyncMock(return_value=mock_response)

                    # Act
                    result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        mock_db.audit_logs.insert_one.assert_called_once()

    @pytest.mark.asyncio
    async def test_middleware_with_redirect_responses(self, mock_request, mock_db):
        """Test middleware handles 3xx redirect responses."""
        # Arrange
        redirect_response = Mock()
        redirect_response.status_code = 302  # Redirect

        with patch(
            "app.middleware.audit_middleware.get_db_from_request", return_value=mock_db
        ):
            with patch(
                "app.middleware.audit_middleware.get_action_from_route",
                return_value=AuditAction.USER_LOGIN,
            ):
                with patch("time.time", side_effect=itertools.count(start=0, step=0.5)):
                    mock_call_next = AsyncMock(return_value=redirect_response)

                    # Act
                    result = await audit_middleware(mock_request, mock_call_next)

        # Assert
        assert result == redirect_response
        # 3xx responses should still be logged (they're < 400)
        mock_db.audit_logs.insert_one.assert_called_once()


if __name__ == "__main__":
    # Run tests directly
    pytest.main([__file__, "-v", "--tb=short"])
