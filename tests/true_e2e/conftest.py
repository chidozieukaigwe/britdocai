"""
E2E test fixtures using REAL services (not mocks)
"""
import asyncio
import logging
import os
import tempfile
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import httpx
import pytest
import pytest_asyncio

try:
    import jwt as _pyjwt

    def _encode_jwt(payload, secret, algorithm="HS256"):
        return _pyjwt.encode(payload, secret, algorithm=algorithm)

except Exception:
    import base64
    import hashlib
    import hmac
    import json

    def _b64url(data: bytes):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    def _encode_jwt(payload, secret, algorithm="HS256"):
        header = {"alg": algorithm, "typ": "JWT"}
        segs = [
            _b64url(
                json.dumps(header, separators=(",", ":"), sort_keys=True).encode(
                    "utf-8"
                )
            ),
            _b64url(
                json.dumps(payload, separators=(",", ":"), sort_keys=True).encode(
                    "utf-8"
                )
            ),
        ]
        signing_input = (".").join(segs).encode("ascii")
        if algorithm.upper().startswith("HS"):
            hash_name = (
                "sha256"
                if algorithm.upper() == "HS256"
                else "sha384"
                if algorithm.upper() == "HS384"
                else "sha512"
            )
            sig = hmac.new(
                secret.encode("utf-8"), signing_input, getattr(hashlib, hash_name)
            ).digest()
            segs.append(_b64url(sig))
            return ".".join(segs)
        # Unsupported algorithm: return unsigned token
        segs.append("")
        return ".".join(segs)


import re

# Determine if we're running a pure E2E run (external API / Dockerized E2E).
# If so, avoid overriding import-time environment flags so the app initializes
# middleware in a production-like manner. For local/unit tests we keep the
# existing behavior of setting test-mode overrides at import-time.
E2E_MODE = (
    os.environ.get("E2E_ONLY", "false").lower() == "true"
    or bool(os.environ.get("USE_EXTERNAL_API"))
    or bool(os.environ.get("API_URL"))
)
# Opt-in strict mode: when TRUE_E2E is set, require production-like behavior
TRUE_E2E = os.environ.get("TRUE_E2E", "false").lower() == "true"

if not E2E_MODE:
    # Force test environment to control auth middleware behaviour for non-E2E runs.
    # Use explicit assignments (not setdefault) so CI / container env vars don't unexpectedly enable global auth
    # during import-time app initialization. Unit/integration tests expect middleware to be disabled or lenient.
    os.environ["AUTH_MIDDLEWARE_GLOBAL"] = "false"
    os.environ["AUTH_MIDDLEWARE_STRICT"] = "false"
    # Whitelist API paths so middleware (if registered) will allow test requests to /api/ endpoints
    os.environ["AUTH_MIDDLEWARE_WHITELIST"] = "/api/"
    # Ensure application config treats this as a testing import-time environment so middleware like
    # api_quota_middleware is not registered during import. This prevents double-reserving quota
    # (middleware + route-dependency) in non-E2E tests.
    os.environ["APP_ENV"] = "testing"

from business_operations.services.subscription_service import \
    SubscriptionService

# Force test environment to control auth middleware behaviour for non-E2E and non-TRUE_E2E runs.
if not E2E_MODE and not TRUE_E2E:
    # Use explicit assignments (not setdefault) so CI / container env vars don't unexpectedly enable global auth
    # during import-time app initialization. Tests expect middleware to be disabled or lenient.
    os.environ["AUTH_MIDDLEWARE_GLOBAL"] = "false"
    os.environ["AUTH_MIDDLEWARE_STRICT"] = "false"
    # Whitelist API paths so middleware (if registered) will allow test requests to /api/ endpoints
    os.environ["AUTH_MIDDLEWARE_WHITELIST"] = "/api/"
    # Ensure application config treats this as a testing import-time environment so middleware like
    # api_quota_middleware is not registered during import. This prevents double-reserving quota
    # (middleware + route-dependency) in non-E2E tests. Setting APP_ENV here mirrors how the
    # initialize_infrastructure fixture sets it later but ensures import-time behavior is correct.
    os.environ["APP_ENV"] = "testing"

import boto3
from botocore.client import Config
from fastapi.testclient import TestClient
from motor.motor_asyncio import AsyncIOMotorClient

from app.main import app  # Your FastAPI application
from ocr_engine.config.dependencies import (get_database_service,
                                            get_file_virus_scanner,
                                            get_pipeline_orchestrator,
                                            get_storage_service)
# Import real services
from ocr_engine.config.factory import get_config
from user_management.auth.auth import get_current_user, get_password_hash
from user_management.models.user_models import UserRole, UserStatus
from user_management.services.auth_service import AuthService
from user_management.services.user_service import UserService

logger = logging.getLogger(__name__)

# Test configuration
TEST_CONFIG = {
    "mongodb_uri": "mongodb://test-mongodb:27017/ocr_test",
    "mongodb_db": "ocr_test",
    "s3_endpoint": "http://test-minio:9000",
    "s3_access_key": "test_access_key",
    "s3_secret_key": "test_secret_key",
    "s3_bucket": "test-pipeline-bucket",
    "test_user_email": "e2e_test@example.com",
    "test_user_password": "TestPassword123!",
    "api_base_url": "http://test-api:8000",
}


# Regex to extract verification link from MailDev-captured email bodies.
# Match either the API path (/api/auth/verify-email?token=...) or the frontend path (/verify-email?token=...)
VERIFICATION_LINK_RE = re.compile(
    r"https?://[^\s'\"<>]+/(?:api/auth/verify-email|verify-email)\?token=[A-Za-z0-9._%-]+"
)


async def fetch_verification_link_for_email(
    email: str, timeout: int = 120, poll_interval: float = 1.0
):
    """Poll mail capture API for an outgoing verification email for `email`.
    Prefer MailDev API (common in the test stack); do not use MailHog.
    Returns the first verification link found or None on timeout.
    """
    maildev_api = os.environ.get("MAILDEV_API_URL", "http://maildev:1080")
    # Give MailDev more time in slow CI environments
    deadline = asyncio.get_event_loop().time() + timeout
    async with httpx.AsyncClient(timeout=5.0) as client:
        while asyncio.get_event_loop().time() < deadline:
            try:
                logger.debug("Polling MailDev for verification email for %s", email)
                # Try MailDev API first (preferred in our Docker test stack)
                try:
                    md_resp = await client.get(f"{maildev_api}/email")
                    if md_resp.status_code == 200:
                        md_data = md_resp.json()
                        for item in md_data:
                            tos = item.get("to", [])
                            if any(email in t.get("address", "") for t in tos):
                                body = item.get("html") or item.get("text") or ""
                                m = VERIFICATION_LINK_RE.search(body)
                                if m:
                                    return m.group(0)
                except Exception:
                    # Fall through to try alternative MailDev endpoints if needed
                    pass

                # Use MailDev API only in our test stack
                try:
                    md_resp = await client.get(f"{maildev_api}/email")
                    if md_resp.status_code == 200:
                        md_data = md_resp.json()
                        for item in md_data:
                            tos = item.get("to", [])
                            if any(email in t.get("address", "") for t in tos):
                                body = item.get("html") or item.get("text") or ""
                                m = VERIFICATION_LINK_RE.search(body)
                                if m:
                                    return m.group(0)
                except Exception:
                    pass
            except Exception:
                # transient network / parsing error; retry until timeout
                pass
            await asyncio.sleep(poll_interval)
    return None


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests"""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    # Ensure async generators are shutdown before closing the loop to avoid
    # 'Event loop is closed' and 'async_finalizer was never awaited' warnings
    try:
        loop.run_until_complete(loop.shutdown_asyncgens())
    except Exception:
        # If shutdown_asyncgens isn't available or fails, proceed to close the loop
        pass
    loop.close()


@pytest.fixture(scope="session")
def test_config():
    """Get test configuration"""
    return TEST_CONFIG


@pytest_asyncio.fixture(scope="session")
async def test_mongodb_client(test_config):
    """Create test MongoDB client"""
    client = AsyncIOMotorClient(test_config["mongodb_uri"])
    db = client[test_config["mongodb_db"]]

    yield db

    # Cleanup: drop database with retry to avoid transient
    # 'DatabaseDropPending' errors when Mongo is still finalizing
    import time

    from pymongo.errors import OperationFailure

    max_attempts = 30
    for attempt in range(1, max_attempts + 1):
        try:
            await client.drop_database(test_config["mongodb_db"])
            break
        except Exception as e:
            # motor wraps pymongo exceptions; check code when available
            code = getattr(e, "code", None)
            if isinstance(e, OperationFailure) or code == 215:
                if attempt == max_attempts:
                    raise
                await asyncio.sleep(1)
                continue
            # Not a transient drop-in-progress error; re-raise
            raise
    try:
        client.close()
    except Exception:
        pass


@pytest.fixture(scope="session")
def test_s3_client(test_config):
    """Create test S3 client (using MinIO)"""
    s3_client = boto3.client(
        "s3",
        endpoint_url=test_config["s3_endpoint"],
        aws_access_key_id=test_config["s3_access_key"],
        aws_secret_access_key=test_config["s3_secret_key"],
        config=Config(signature_version="s3v4"),
        region_name="us-east-1",
    )

    # Create test bucket
    try:
        s3_client.create_bucket(Bucket=test_config["s3_bucket"])
    except Exception:
        pass

    yield s3_client

    # Cleanup - delete all objects
    try:
        objects = s3_client.list_objects_v2(Bucket=test_config["s3_bucket"])
        if "Contents" in objects:
            for obj in objects["Contents"]:
                s3_client.delete_object(Bucket=test_config["s3_bucket"], Key=obj["Key"])
        s3_client.delete_bucket(Bucket=test_config["s3_bucket"])
    except Exception:
        pass


@pytest_asyncio.fixture(scope="session")
async def initialize_infrastructure(test_config, test_mongodb_client, test_s3_client):
    """
    Initialize infrastructure registry for E2E tests using real services
    """
    from ocr_engine.config.factory import get_config, reload_config
    from ocr_engine.config.infrastructure.registry import \
        infrastructure_registry

    # Clear any existing registry
    infrastructure_registry.clear()

    logger.info("Initializing infrastructure for E2E tests...")

    try:
        # Import the bootstrap
        from ocr_engine.config.app_bootstrap import ApplicationBootstrap

        # Get config
        config = get_config()

        # Override config for test environment (only set APP_ENV for non-E2E runs)
        import os

        try:
            E2E_MODE
        except NameError:
            E2E_MODE = (
                os.environ.get("E2E_ONLY", "false").lower() == "true"
                or bool(os.environ.get("USE_EXTERNAL_API"))
                or bool(os.environ.get("API_URL"))
            )

        if not E2E_MODE:
            os.environ["APP_ENV"] = "testing"
        os.environ["MONGODB_URI"] = test_config["mongodb_uri"]
        os.environ["MONGODB_DB"] = test_config["mongodb_db"]
        os.environ["STORAGE_ENDPOINT_URL"] = test_config["s3_endpoint"]
        os.environ["AWS_ACCESS_KEY_ID"] = test_config["s3_access_key"]
        os.environ["AWS_SECRET_ACCESS_KEY"] = test_config["s3_secret_key"]
        os.environ["STORAGE_BUCKET"] = test_config["s3_bucket"]

        # Ensure a test internal API token exists so admin endpoints protected by
        # X-INTERNAL-TOKEN will accept requests made from the test process.
        # We set a default here but allow CI to override via environment if desired.
        os.environ["INTERNAL_API_TOKEN"] = os.environ.get(
            "INTERNAL_API_TOKEN", "test_internal_api_token"
        )

        # Reload config with test values
        config = reload_config()

        # Initialize infrastructure bootstrap
        bootstrap = ApplicationBootstrap(config)

        bootstrap_result = await bootstrap.initialize()

        if not bootstrap_result["success"]:
            logger.error(
                f"Test infrastructure bootstrap failed: {bootstrap_result['errors']}"
            )
            # For E2E tests, we need real infrastructure, so we should fail
            raise RuntimeError(
                f"Infrastructure bootstrap failed: {bootstrap_result['errors']}"
            )

        logger.info("Infrastructure initialized successfully")

        yield bootstrap

        # Cleanup
        await bootstrap.shutdown()
        # Remove test log handler if we attached one
        try:
            if hasattr(bootstrap, "_test_log_handler"):
                logging.getLogger().removeHandler(bootstrap._test_log_handler)
        except Exception:
            pass
        logger.info("Infrastructure shutdown complete")

    except ImportError as e:
        logger.error(f"Failed to import bootstrap: {e}")
        raise
    except Exception as e:
        logger.error(f"Failed to initialize infrastructure: {e}")
        raise


@pytest_asyncio.fixture(scope="function", autouse=True)
async def ensure_infrastructure_ready(initialize_infrastructure):
    """
    Ensure infrastructure is ready before each test
    """
    from ocr_engine.config.infrastructure.registry import \
        infrastructure_registry

    if not infrastructure_registry.is_initialized():
        logger.warning("Infrastructure not initialized, trying to re-initialize...")
        # Re-initialize if needed
        # The `initialize_infrastructure` fixture yields an ApplicationBootstrap instance.
        # Calling `await initialize_infrastructure` attempted to await that instance (TypeError).
        # Instead, call its `initialize()` coroutine if available to perform re-initialization.
        try:
            boot = initialize_infrastructure
            if hasattr(boot, "initialize") and callable(getattr(boot, "initialize")):
                result = await boot.initialize()
                if not result.get("success", False):
                    logger.error(f"Reinitialization attempt failed: {result}")
                    raise RuntimeError(f"Reinitialization failed: {result}")
            else:
                # If the fixture did not provide a bootstrap instance, raise a clear error
                raise RuntimeError(
                    "initialize_infrastructure fixture did not provide ApplicationBootstrap instance"
                )
        except Exception as e:
            logger.error(f"Failed to reinitialize infrastructure: {e}")
            raise

    yield

    # Keep infrastructure between tests - don't clear


# In conftest.py - Update real_virus_scanner fixture
@pytest_asyncio.fixture(scope="session")
async def real_virus_scanner(test_config):
    """Get real virus scanner for E2E tests"""
    import os
    import shutil
    import socket
    import time

    from ocr_engine.utils.virus_scanner import FileVirusScanner

    # Prefer clamd (daemon) when CLAMD_HOST is provided; fall back to configured path
    clamd_host = os.environ.get("CLAMD_HOST") or test_config.get("CLAMD_HOST")

    if clamd_host:
        # clamd_host may be host:port or host; default port 3310
        if ":" in clamd_host:
            host, port = clamd_host.split(":", 1)
            port = int(port)
        else:
            host = clamd_host
            port = 3310

        # Wait for clamd to be reachable before proceeding (best-effort)
        reachable = False
        for _ in range(12):
            try:
                with socket.create_connection((host, port), timeout=2):
                    reachable = True
                    break
            except Exception:
                time.sleep(1)

        if not reachable:
            logger.warning(
                f"CLAMD_HOST={clamd_host} not reachable; virus scanner may fallback to clamscan"
            )

        # Prefer clamdscan binary when daemon is present
        clamdscan_path = shutil.which("clamdscan") or "/usr/bin/clamdscan"
        scanner_path = clamdscan_path
    else:
        # Use test-specific scanner path if configured
        scanner_path = test_config.get("clamav_path", "/usr/bin/clamscan")

    logger.info(f"Initializing virus scanner for tests: {scanner_path}")

    # Create scanner
    scanner = FileVirusScanner(scanner_path=scanner_path)

    # Initialize async (now handles lazy initialization)
    is_available = await scanner.is_available

    if is_available:
        logger.info(f"Virus scanner available for tests (path={scanner.scanner_path})")
    else:
        # Fail fast: tests must use a real ClamAV daemon in E2E mode.
        raise RuntimeError(
            f"Virus scanner not available for tests (path={scanner.scanner_path}). "
            "Ensure ClamAV daemon is running and CLAMD_HOST is set for E2E tests."
        )

    return scanner


@pytest.fixture
def api_base_url():
    """Get API base url"""
    api_url_base = "http://test-api:8000"
    return api_url_base
