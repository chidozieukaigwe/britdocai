"""
Test suite for security headers middleware.
This module tests that all required security headers are properly set on responses.
"""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.middleware.security_headers import security_headers_middleware

pytestmark = pytest.mark.unit


class TestSecurityHeadersMiddleware:
    """Test suite for security headers middleware functionality."""

    @pytest.fixture
    def mock_request(self):
        """Create a mock request object."""
        return Mock(spec=Request)

    @pytest.fixture
    def mock_response(self):
        """Create a mock response object with headers dict."""
        response = Mock()
        response.headers = {}
        return response

    @pytest.fixture
    def test_app(self):
        """Create a test FastAPI application with the middleware."""
        app = FastAPI()

        @app.middleware("http")
        async def add_security_headers(request: Request, call_next):
            return await security_headers_middleware(request, call_next)

        @app.get("/test-endpoint")
        async def test_endpoint():
            return {"message": "Hello, World!"}

        @app.get("/test-error")
        async def test_error():
            raise ValueError("Test error")

        @app.post("/test-post")
        async def test_post():
            return {"status": "created"}

        return app

    @pytest.mark.asyncio
    async def test_all_security_headers_present(self, mock_request, mock_response):
        """Test that all required security headers are added to the response."""
        # Arrange
        expected_headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "X-XSS-Protection": "1; mode=block",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=(),",
        }

        mock_call_next = AsyncMock(return_value=mock_response)

        # Act
        result = await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        assert result == mock_response
        assert len(result.headers) == len(expected_headers)

        for header, expected_value in expected_headers.items():
            assert header in result.headers
            assert result.headers[header] == expected_value

    @pytest.mark.asyncio
    async def test_middleware_preserves_existing_headers(self, mock_request):
        """Test that middleware preserves headers already set on the response."""
        # Arrange
        existing_headers = {
            "Cache-Control": "no-cache",
            "Content-Type": "application/json",
        }

        mock_response = Mock()
        mock_response.headers = existing_headers.copy()

        mock_call_next = AsyncMock(return_value=mock_response)

        # Act
        result = await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        # Check that existing headers are preserved
        for header, value in existing_headers.items():
            assert result.headers[header] == value

        # Check that security headers are added
        assert "X-Content-Type-Options" in result.headers
        assert "X-Frame-Options" in result.headers
        # Total headers should be existing + security headers
        assert len(result.headers) == len(existing_headers) + 7

    @pytest.mark.asyncio
    async def test_middleware_overrides_conflicting_headers(self, mock_request):
        """Test that security headers override any existing conflicting headers."""
        # Arrange
        mock_response = Mock()
        mock_response.headers = {
            "X-Frame-Options": "ALLOW-FROM https://example.com",  # Will be overridden
            "Custom-Header": "custom-value",  # Will be preserved
        }

        mock_call_next = AsyncMock(return_value=mock_response)

        # Act
        result = await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        # Security header should override existing value
        assert result.headers["X-Frame-Options"] == "DENY"
        # Custom header should be preserved
        assert result.headers["Custom-Header"] == "custom-value"

    @pytest.mark.asyncio
    async def test_middleware_propagates_exceptions(self, mock_request):
        """Test that middleware properly propagates exceptions from the next callable."""
        # Arrange
        exception_message = "Test exception"
        mock_call_next = AsyncMock(side_effect=RuntimeError(exception_message))

        # Act & Assert
        with pytest.raises(RuntimeError) as exc_info:
            await security_headers_middleware(mock_request, mock_call_next)

        assert str(exc_info.value) == exception_message
        mock_call_next.assert_called_once_with(mock_request)

    @pytest.mark.asyncio
    async def test_middleware_with_empty_response_headers(self, mock_request):
        """Test middleware with response that initially has no headers."""
        # Arrange
        mock_response = Mock()
        mock_response.headers = {}  # Empty headers

        mock_call_next = AsyncMock(return_value=mock_response)

        # Act
        result = await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        assert len(result.headers) == 7  # All security headers should be added
        assert "X-Content-Type-Options" in result.headers

    def test_middleware_integration_with_fastapi(self, test_app):
        """Integration test with actual FastAPI application."""
        # Arrange
        client = TestClient(test_app)

        # Act
        response = client.get("/test-endpoint")

        # Assert
        assert response.status_code == 200

        # Check security headers are present
        security_headers = [
            "X-Content-Type-Options",
            "X-Frame-Options",
            "X-XSS-Protection",
            "Strict-Transport-Security",
            "Referrer-Policy",
            "Content-Security-Policy",
            "Permissions-Policy",
        ]

        for header in security_headers:
            assert header in response.headers
            assert response.headers[header] is not None
            assert len(response.headers[header]) > 0

        # Verify specific header values
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["X-Content-Type-Options"] == "nosniff"

    def test_middleware_with_different_http_methods(self, test_app):
        """Test that security headers are added for different HTTP methods."""
        # Arrange
        client = TestClient(test_app)

        test_cases = [
            ("GET", "/test-endpoint"),
            ("POST", "/test-post"),
        ]

        for method, path in test_cases:
            # Act
            if method == "GET":
                response = client.get(path)
            elif method == "POST":
                response = client.post(path)
            else:
                continue

            # Assert
            assert response.status_code in [200, 201]
            assert "X-Content-Type-Options" in response.headers
            assert response.headers["X-Content-Type-Options"] == "nosniff"

    def test_middleware_with_error_responses(self, test_app):
        """Test that security headers are added even on error responses."""
        # Arrange
        client = TestClient(test_app)

        # We need to register an exception handler to catch the error
        # and return a proper response so middleware can add headers
        @test_app.exception_handler(ValueError)
        async def value_error_handler(request: Request, exc: ValueError):
            return JSONResponse(status_code=400, content={"detail": str(exc)})

        # Act - Now the exception will be handled and middleware can add headers
        response = client.get("/test-error")

        # Assert
        # Even though endpoint raises an error, middleware should still add headers
        # because it's handled by the exception handler
        assert "X-Content-Type-Options" in response.headers
        assert "X-Frame-Options" in response.headers
        assert response.status_code == 400  # Error response status

    @pytest.mark.asyncio
    async def test_middleware_called_once_per_request(
        self, mock_request, mock_response
    ):
        """Test that the next callable is called exactly once."""
        # Arrange
        mock_call_next = AsyncMock(return_value=mock_response)

        # Act
        await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        mock_call_next.assert_called_once_with(mock_request)

    @pytest.mark.asyncio
    async def test_middleware_response_immutability(self, mock_request):
        """Test that middleware doesn't modify response beyond headers."""
        # Arrange
        original_response = Mock()
        original_response.headers = {}
        original_response.status_code = 201
        original_response.body = b"test body"

        mock_call_next = AsyncMock(return_value=original_response)

        # Act
        result = await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        assert result.status_code == 201
        assert result.body == b"test body"
        assert result.headers["X-Content-Type-Options"] == "nosniff"

    @pytest.mark.parametrize(
        "header_name,header_value",
        [
            ("X-Content-Type-Options", "nosniff"),
            ("X-Frame-Options", "DENY"),
            ("X-XSS-Protection", "1; mode=block"),
            ("Strict-Transport-Security", "max-age=31536000; includeSubDomains"),
            ("Referrer-Policy", "strict-origin-when-cross-origin"),
            (
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'",
            ),
            ("Permissions-Policy", "camera=(), microphone=(), geolocation=(),"),
        ],
    )
    @pytest.mark.asyncio
    async def test_each_security_header_individually(
        self, mock_request, mock_response, header_name, header_value
    ):
        """Parameterized test for each security header individually."""
        # Arrange
        mock_call_next = AsyncMock(return_value=mock_response)

        # Act
        result = await security_headers_middleware(mock_request, mock_call_next)

        # Assert
        assert header_name in result.headers
        assert result.headers[header_name] == header_value


class TestSecurityHeadersProductionScenarios:
    """Test scenarios that simulate production conditions."""

    @pytest.fixture
    def high_load_app(self):
        """Create an app for load testing simulation."""
        app = FastAPI()

        @app.middleware("http")
        async def add_security_headers(request: Request, call_next):
            return await security_headers_middleware(request, call_next)

        @app.get("/load-test")
        async def load_test():
            return {"status": "ok"}

        return app

    def test_concurrent_requests_headers_isolation(self, high_load_app):
        """Test that headers are properly isolated during concurrent requests."""
        import concurrent.futures
        import threading

        client = TestClient(high_load_app)

        def make_request():
            """Make a request and return the X-Frame-Options header."""
            response = client.get("/load-test")
            return response.headers.get("X-Frame-Options")

        # Make multiple concurrent requests
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(make_request) for _ in range(10)]
            results = [
                future.result() for future in concurrent.futures.as_completed(futures)
            ]

        # All responses should have the correct header
        assert all(result == "DENY" for result in results)
        assert len(set(results)) == 1  # All values should be identical

    def test_header_values_correctness(self):
        """Test that header values follow security best practices."""
        # Get the actual security headers dict from the middleware
        # This is a bit of a hack since the dict is inside the function
        import inspect

        from app.middleware.security_headers import security_headers_middleware

        source = inspect.getsource(security_headers_middleware)

        # Extract the security_headers dictionary from the source
        import re

        dict_match = re.search(r"security_headers\s*=\s*{([^}]+)}", source, re.DOTALL)
        assert dict_match is not None, "Could not find security_headers dictionary"

        # Parse the dictionary (simplified parsing for test purposes)
        dict_text = dict_match.group(1)

        # Verify critical security values
        assert "X-Frame-Options" in dict_text
        assert "DENY" in dict_text
        assert "X-Content-Type-Options" in dict_text
        assert "nosniff" in dict_text
        assert "max-age=31536000" in dict_text  # HSTS should have max-age


if __name__ == "__main__":
    # Run tests directly
    pytest.main([__file__, "-v", "--tb=short"])
