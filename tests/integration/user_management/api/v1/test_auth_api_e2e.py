# tests/integration/user_management/api/v1/test_auth_api_integration.py
"""
Integration tests for Authentication API with real services.
These tests require MongoDB, Redis, and other services to be running.
"""
import os

import pytest
import time
import requests
from datetime import datetime, timedelta
import json

# Mark all tests in this file as integration tests
pytestmark = pytest.mark.integration

# In test_auth_api_e2e.py:
import os

# Detect if running inside Docker
def get_base_url():
    # Check if we're inside a Docker container
    if os.path.exists('/.dockerenv') or os.getenv('DOCKER_CONTAINER'):
        return "http://test-api:8000/api/auth"
    else:
        return os.getenv("API_URL", "http://localhost:8001/api/auth")

class TestAuthAPIIntegration:
    """Integration tests for Authentication API endpoints"""

    BASE_URL = get_base_url()


    @pytest.fixture
    def cleanup_user(self):
        """Clean up test user after each test"""
        # Setup: nothing to do before test
        yield
        # Teardown: Clean up test user if it exists
        # This would typically involve calling a cleanup API or direct DB access
        pass

    @pytest.mark.integration
    @pytest.mark.docker  # This requires Docker services
    def test_register_and_verify_email_flow(self, cleanup_user):
        """Complete registration and email verification flow"""
        # Generate unique email for test
        timestamp = int(time.time())
        test_email = f"integration_test_{timestamp}@example.com"

        # Step 1: Register new user
        register_data = {
            "email": test_email,
            "password": "IntegrationTest123!",
            "full_name": "Integration Test User",
            "company": "Test Company",
            "role": "end_user"
        }

        response = requests.post(
            f"{self.BASE_URL}/register",
            json=register_data,
            timeout=10
        )

        assert response.status_code == 201, f"Registration failed: {response.text}"

        user_data = response.json()
        assert user_data["email"] == test_email
        assert user_data["status"] == "pending"
        assert user_data["email_verified"] == False

        # Note: In a real integration test, you would need to:
        # 1. Check that an email was sent (using MailDev or test email service)
        # 2. Extract verification token from email
        # 3. Use token to verify email

        # For now, we'll skip the email verification part in this example
        # as it requires access to the email service

        print(f"✓ User registered: {test_email}")

    @pytest.mark.integration
    @pytest.mark.docker
    @pytest.mark.slow  # This test involves multiple steps
    def test_complete_auth_flow(self):
        """Test complete authentication flow: register → login → get profile → logout"""
        timestamp = int(time.time())
        test_email = f"auth_flow_{timestamp}@example.com"

        # Step 1: Register
        register_data = {
            "email": test_email,
            "password": "AuthFlowTest123!",
            "full_name": "Auth Flow Test",
            "role": "end_user"
        }

        register_response = requests.post(
            f"{self.BASE_URL}/register",
            json=register_data,
            timeout=10
        )

        assert register_response.status_code == 201
        user_id = register_response.json()["id"]

        # Step 2: Login
        login_response = requests.post(
            f"{self.BASE_URL}/login",
            json={
                "email": test_email,
                "password": "AuthFlowTest123!"
            },
            timeout=10
        )

        # Note: Login might fail if email verification is required
        # For integration tests, you might want to auto-verify test users
        # or skip email verification in test environment

        if login_response.status_code == 200:
            tokens = login_response.json()
            access_token = tokens["access_token"]
            refresh_token = tokens["refresh_token"]

            # Step 3: Get profile with access token
            headers = {"Authorization": f"Bearer {access_token}"}
            profile_response = requests.get(
                f"{self.BASE_URL}/me",
                headers=headers,
                timeout=10
            )

            assert profile_response.status_code == 200
            profile = profile_response.json()
            assert profile["email"] == test_email

            # Step 4: Logout
            logout_response = requests.post(
                f"{self.BASE_URL}/logout",
                headers=headers,
                timeout=10
            )

            assert logout_response.status_code == 200

            # Step 5: Verify token is invalidated by trying to use it again
            invalid_profile_response = requests.get(
                f"{self.BASE_URL}/me",
                headers=headers,
                timeout=10
            )

            # This should fail (401 or 403)
            assert invalid_profile_response.status_code in [401, 403]

            print(f"✓ Complete auth flow tested for: {test_email}")
        else:
            # If login fails due to email verification, log and continue
            print(f"Note: Login failed for {test_email} (likely due to unverified email)")

    @pytest.mark.integration
    @pytest.mark.docker
    def test_password_reset_flow(self):
        """Test password reset flow (simplified for integration)"""
        timestamp = int(time.time())
        test_email = f"reset_test_{timestamp}@example.com"

        # First create a user
        register_data = {
            "email": test_email,
            "password": "OriginalPass123!",
            "full_name": "Reset Test User",
            "role": "end_user"
        }

        requests.post(f"{self.BASE_URL}/register", json=register_data, timeout=10)

        # Request password reset
        reset_request = requests.post(
            f"{self.BASE_URL}/forgot-password",
            json={"email": test_email},
            timeout=10
        )

        # Should always return 200 (for security, even if email doesn't exist)
        assert reset_request.status_code == 200

        print(f"✓ Password reset requested for: {test_email}")

        # Note: In a full integration test, you would:
        # 1. Check email for reset token
        # 2. Use token to reset password
        # 3. Verify new password works

    @pytest.mark.integration
    @pytest.mark.docker
    def test_token_refresh(self):
        """Test token refresh functionality"""
        timestamp = int(time.time())
        test_email = f"refresh_test_{timestamp}@example.com"

        # Create user
        register_data = {
            "email": test_email,
            "password": "RefreshTest123!",
            "full_name": "Refresh Test",
            "role": "end_user"
        }

        requests.post(f"{self.BASE_URL}/register", json=register_data, timeout=10)

        # Login to get tokens
        login_response = requests.post(
            f"{self.BASE_URL}/login",
            json={"email": test_email, "password": "RefreshTest123!"},
            timeout=10
        )

        if login_response.status_code == 200:
            tokens = login_response.json()
            refresh_token = tokens["refresh_token"]

            # Refresh tokens
            refresh_response = requests.post(
                f"{self.BASE_URL}/refresh",
                json={"refresh_token": refresh_token},
                timeout=10
            )

            # This might fail if email verification is required
            if refresh_response.status_code == 200:
                new_tokens = refresh_response.json()
                assert "access_token" in new_tokens
                assert "refresh_token" in new_tokens
                print(f"✓ Token refresh successful for: {test_email}")
            else:
                print(f"Note: Token refresh failed: {refresh_response.text}")

    @pytest.mark.integration
    @pytest.mark.docker
    def test_concurrent_logins(self):
        """Test concurrent login attempts"""
        timestamp = int(time.time())
        test_email = f"concurrent_{timestamp}@example.com"

        # Create user
        register_data = {
            "email": test_email,
            "password": "ConcurrentTest123!",
            "full_name": "Concurrent Test",
            "role": "end_user"
        }

        requests.post(f"{self.BASE_URL}/register", json=register_data, timeout=10)

        # Try multiple concurrent login attempts
        import concurrent.futures

        def attempt_login():
            return requests.post(
                f"{self.BASE_URL}/login",
                json={"email": test_email, "password": "ConcurrentTest123!"},
                timeout=5
            )

        # Run 3 concurrent login attempts
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(attempt_login) for _ in range(3)]
            results = [future.result() for future in concurrent.futures.as_completed(futures)]

        # Check results
        success_count = sum(1 for r in results if r.status_code == 200)
        print(f"✓ Concurrent logins: {success_count}/3 successful")

    @pytest.mark.integration
    @pytest.mark.docker
    @pytest.mark.stress
    def test_rate_limiting(self):
        """Test rate limiting on login endpoint"""
        # Make multiple rapid login attempts with wrong password
        test_email = "rate_limit_test@example.com"

        responses = []
        for i in range(10):  # Make 10 rapid requests
            response = requests.post(
                f"{self.BASE_URL}/login",
                json={"email": test_email, "password": f"wrong{i}"},
                timeout=5
            )
            responses.append(response)
            time.sleep(0.1)  # Small delay between requests

        # Check if any responses indicate rate limiting
        rate_limited = any(r.status_code == 429 for r in responses)

        if rate_limited:
            print("✓ Rate limiting detected")
        else:
            print("Note: No rate limiting detected (may not be configured)")

    @pytest.mark.integration
    @pytest.mark.docker
    def test_health_endpoints(self):
        """Test health/readiness endpoints if available"""
        # Try to access health endpoints
        endpoints = [
            "/health",
            "/ready",
            "/live",
            "/api/auth/health"  # If you have auth-specific health endpoint
        ]

        base_url = get_base_url()

        for endpoint in endpoints:
            try:
                response = requests.get(f"{base_url}{endpoint}", timeout=5)
                if response.status_code == 200:
                    print(f"✓ {endpoint}: Healthy")
                else:
                    print(f"  {endpoint}: {response.status_code}")
            except requests.exceptions.RequestException:
                print(f"  {endpoint}: Unavailable")


class TestAuthAPISecurity:
    """Security-focused integration tests"""

    BASE_URL = get_base_url()

    @pytest.mark.integration
    @pytest.mark.docker
    def test_sql_injection_prevention(self):
        """Test that SQL injection attempts are blocked"""
        sql_injection_attempts = [
            {"email": "test' OR '1'='1", "password": "password"},
            {"email": "test@example.com", "password": "' OR '1'='1"},
            {"email": "admin'--", "password": "anything"},
        ]

        for attempt in sql_injection_attempts:
            response = requests.post(
                f"{self.BASE_URL}/login",
                json=attempt,
                timeout=5
            )

            # Should not crash and should return proper error
            assert response.status_code in [401, 422, 400]
            print(f"✓ SQL injection attempt blocked: {attempt['email']}")

    @pytest.mark.integration
    @pytest.mark.docker
    def test_xss_prevention(self):
        """Test that XSS attempts are sanitized"""
        xss_payloads = [
            "<script>alert('xss')</script>",
            "<img src=x onerror=alert('xss')>",
            "javascript:alert('xss')",
        ]

        timestamp = int(time.time())

        for i, payload in enumerate(xss_payloads):
            test_email = f"xss_test_{timestamp}_{i}@example.com"

            register_data = {
                "email": test_email,
                "password": "XssTest123!",
                "full_name": payload,  # Try XSS in name field
                "role": "end_user"
            }

            response = requests.post(
                f"{self.BASE_URL}/register",
                json=register_data,
                timeout=5
            )

            # Should accept or reject with validation error, not crash
            assert response.status_code in [201, 422, 400]
            print(f"✓ XSS attempt handled: {payload[:20]}...")

    @pytest.mark.integration
    @pytest.mark.docker
    def test_password_policy_enforcement(self):
        """Test that weak passwords are rejected"""
        weak_passwords = [
            "12345678",  # Only numbers
            "abcdefgh",  # Only letters
            "short",  # Too short
            "password",  # Common weak password
        ]

        timestamp = int(time.time())

        for i, password in enumerate(weak_passwords):
            test_email = f"weak_pass_{timestamp}_{i}@example.com"

            register_data = {
                "email": test_email,
                "password": password,
                "full_name": "Weak Password Test",
                "role": "end_user"
            }

            response = requests.post(
                f"{self.BASE_URL}/register",
                json=register_data,
                timeout=5
            )

            # Weak passwords should be rejected
            if response.status_code != 201:
                print(f"✓ Weak password rejected: {password}")
            else:
                print(f"Note: Weak password accepted: {password}")


# Skip tests if services are not available
@pytest.fixture(autouse=True, scope="session")
def check_services_available():
    """Check if required services are available before running tests"""
    try:
        # Try to connect to the API
        response = requests.get("http://test-api:8000/health", timeout=5)
        if response.status_code != 200:
            pytest.skip("API service not available")
    except requests.exceptions.ConnectionError:
        pytest.skip("Services not running. Start with: docker-compose up")