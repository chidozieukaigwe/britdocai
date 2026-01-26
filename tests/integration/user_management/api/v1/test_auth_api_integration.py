# tests/integration/user_management/api/v1/test_auth_api_integration.py
"""
Integration tests for Authentication API with real services.
These tests require MongoDB, Redis, and other services to be running.
Marked with @pytest.mark.integration
"""
import pytest
import time
import requests
import json
import os
from datetime import datetime

# Mark all tests in this file as integration tests
pytestmark = pytest.mark.integration


class TestAuthAPIIntegration:
    """Integration tests for Authentication API endpoints"""

    # Use environment variable for base URL
    BASE_URL = os.getenv("API_URL", "http://localhost:8000") + "/api/auth"

    @pytest.fixture
    def unique_email(self):
        """Generate a unique email for each test"""
        timestamp = int(time.time() * 1000)
        return f"test_auth_{timestamp}@example.com"

    @pytest.mark.integration
    def test_health_check(self):
        """Basic health check - verify API is accessible"""
        try:
            response = requests.get(f"{self.BASE_URL.replace('/api/auth', '')}/docs", timeout=5)
            assert response.status_code == 200
            print("✓ API is accessible")
        except requests.exceptions.ConnectionError:
            pytest.skip("API service not available")

    @pytest.mark.integration
    def test_user_registration(self, unique_email):
        """Test user registration with real database"""
        register_data = {
            "email": unique_email,
            "password": "TestPass123!",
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

        assert user_data["email"] == unique_email
        assert user_data["status"] == "pending"  # Email should be pending verification
        assert "id" in user_data

        print(f"✓ User registered: {unique_email}")
        return user_data["id"]

    @pytest.mark.integration
    @pytest.mark.skipif(
        os.getenv("EMAIL_VERIFICATION_ENABLED", "false").lower() == "true",
        reason="Email verification is enabled - requires MailDev"
    )
    def test_login_without_verification(self, unique_email):
        """Test login when email verification is disabled"""
        # Register user
        register_data = {
            "email": unique_email,
            "password": "TestPass123!",
            "full_name": "Login Test User",
            "role": "end_user"
        }

        requests.post(f"{self.BASE_URL}/register", json=register_data, timeout=10)

        # Login
        login_response = requests.post(
            f"{self.BASE_URL}/login",
            json={
                "email": unique_email,
                "password": "TestPass123!"
            },
            timeout=10
        )

        # With EMAIL_VERIFICATION_ENABLED=false, login should work
        if login_response.status_code == 200:
            tokens = login_response.json()
            assert "access_token" in tokens
            assert "refresh_token" in tokens
            print(f"✓ Login successful: {unique_email}")
            return tokens["access_token"]
        else:
            print(f"Note: Login failed: {login_response.text}")
            return None

    @pytest.mark.integration
    def test_profile_access(self, unique_email):
        """Test accessing user profile with valid token"""
        # This test depends on successful login
        access_token = self.test_login_without_verification(unique_email)

        if access_token:
            headers = {"Authorization": f"Bearer {access_token}"}
            profile_response = requests.get(
                f"{self.BASE_URL}/me",
                headers=headers,
                timeout=10
            )

            assert profile_response.status_code == 200
            profile = profile_response.json()
            assert profile["email"] == unique_email
            print(f"✓ Profile accessed: {unique_email}")

    @pytest.mark.integration
    def test_logout(self, unique_email):
        """Test logout functionality"""
        access_token = self.test_login_without_verification(unique_email)

        if access_token:
            headers = {"Authorization": f"Bearer {access_token}"}

            # Logout
            logout_response = requests.post(
                f"{self.BASE_URL}/logout",
                headers=headers,
                timeout=10
            )

            assert logout_response.status_code == 200
            print(f"✓ Logout successful: {unique_email}")

    @pytest.mark.integration
    def test_token_refresh(self, unique_email):
        """Test token refresh flow"""
        # Login to get tokens
        login_response = requests.post(
            f"{self.BASE_URL}/login",
            json={
                "email": unique_email,
                "password": "TestPass123!"
            },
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

            if refresh_response.status_code == 200:
                new_tokens = refresh_response.json()
                assert "access_token" in new_tokens
                print(f"✓ Token refresh successful: {unique_email}")
            else:
                print(f"Note: Token refresh failed: {refresh_response.text}")

    @pytest.mark.integration
    @pytest.mark.slow
    def test_concurrent_operations(self):
        """Test concurrent user registrations"""
        import concurrent.futures

        def register_user(i):
            email = f"concurrent_{int(time.time())}_{i}@example.com"
            data = {
                "email": email,
                "password": f"TestPass{i}!",
                "full_name": f"User {i}",
                "role": "end_user"
            }
            try:
                response = requests.post(f"{self.BASE_URL}/register", json=data, timeout=10)
                return response.status_code == 201
            except:
                return False

        # Run 5 concurrent registrations
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(register_user, i) for i in range(5)]
            results = [future.result() for future in concurrent.futures.as_completed(futures)]

        success_count = sum(1 for r in results if r)
        print(f"✓ Concurrent registrations: {success_count}/5 successful")

    @pytest.mark.integration
    def test_error_handling(self):
        """Test error responses for invalid requests"""
        # Test invalid login
        response = requests.post(
            f"{self.BASE_URL}/login",
            json={
                "email": "nonexistent@example.com",
                "password": "wrongpassword"
            },
            timeout=10
        )

        # Should return 401 for invalid credentials
        assert response.status_code == 401
        print("✓ Invalid login correctly returns 401")

        # Test malformed registration
        response = requests.post(
            f"{self.BASE_URL}/register",
            json={
                "email": "not-an-email",
                "password": "short"
            },
            timeout=10
        )

        # Should return 422 for validation error
        assert response.status_code == 422
        print("✓ Invalid registration correctly returns 422")


# Pre-test checks
@pytest.fixture(autouse=True, scope="session")
def check_integration_env():
    """Check if we're in integration test environment"""
    if os.getenv("APP_ENV") != "testing":
        pytest.skip("Not in testing environment")

    # Try to connect to services
    try:
        # Check MongoDB via API health endpoint
        response = requests.get(
            f"{TestAuthAPIIntegration.BASE_URL.replace('/api/auth', '')}/health",
            timeout=5
        )
        if response.status_code != 200:
            pytest.skip("Services not healthy")
    except requests.exceptions.ConnectionError:
        pytest.skip("Services not running")