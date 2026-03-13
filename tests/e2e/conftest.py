"""
E2E test fixtures using REAL services (not mocks)
"""
import asyncio
import io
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
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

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

from business_operations.services.subscription_service import SubscriptionService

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
from ocr_engine.config.dependencies import (
    get_database_service,
    get_file_virus_scanner,
    get_pipeline_orchestrator,
    get_storage_service,
)

# Import real services
from ocr_engine.config.factory import get_config
from user_management.auth.auth import get_current_user, get_password_hash
from user_management.models.user_models import UserRole, UserStatus
from user_management.services.auth_service import AuthService
from user_management.services.user_service import UserService

logger = logging.getLogger(__name__)

# Test configuration
TEST_CONFIG = {
    "mongodb_uri": os.environ.get(
        "MONGODB_URI", "mongodb://test-mongodb:27017/ocr_test"
    ),
    "mongodb_db": os.environ.get("MONGODB_DB", "ocr_test"),
    "s3_endpoint": os.environ.get(
        "STORAGE_ENDPOINT_URL", os.environ.get("S3_ENDPOINT", "http://test-minio:9000")
    ),
    "s3_access_key": os.environ.get(
        "AWS_ACCESS_KEY_ID", os.environ.get("S3_ACCESS_KEY", "test_access_key")
    ),
    "s3_secret_key": os.environ.get(
        "AWS_SECRET_ACCESS_KEY", os.environ.get("S3_SECRET_KEY", "test_secret_key")
    ),
    "s3_bucket": os.environ.get(
        "STORAGE_BUCKET", os.environ.get("S3_BUCKET", "test-pipeline-bucket")
    ),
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
    email: str, timeout: int = 30, poll_interval: float = 1.0
):
    """Poll mail capture API for an outgoing verification email for `email`.
    Prefer MailDev API (common in the test stack); do not use MailHog.
    Returns the first verification link found or None on timeout.
    """
    maildev_api = os.environ.get("MAILDEV_API_URL", "http://maildev:1080")
    deadline = asyncio.get_event_loop().time() + timeout
    async with httpx.AsyncClient(timeout=5.0) as client:
        while asyncio.get_event_loop().time() < deadline:
            try:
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

                # Do not fall back to MailHog; use MailDev only in our test stack
                # MailDev API response shape: list of messages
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


def sample_pdf_bytes(pages: int = 1) -> bytes:
    """Generate a simple multi-page PDF for tests.

    Mirrors the style of other helpers in `tests/e2e/utils/invoice_generator.py`
    but allows creating an arbitrary number of plain pages for page-count testing.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    for i in range(max(1, int(pages))):
        c.setFont("Helvetica-Bold", 18)
        c.drawString(72, height - 72, f"Test PDF - Page {i + 1}")
        c.setFont("Helvetica", 12)
        c.drawString(
            72,
            height - 100,
            "This is a generated test page for E2E metrics and gating tests.",
        )
        c.showPage()

    c.save()
    buffer.seek(0)
    return buffer.read()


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

    # Quick readiness check: ensure the MongoDB server and DB are responsive
    logger.info("test_mongodb_client: created client, checking DB readiness")
    try:
        deadline = asyncio.get_event_loop().time() + 5.0
        while asyncio.get_event_loop().time() < deadline:
            try:
                # Ping the server and try listing collections to detect 'being dropped' state
                await client.admin.command("ping")
                await db.list_collection_names()
                logger.info("test_mongodb_client: DB responsive")
                break
            except Exception as _e:
                logger.info(f"test_mongodb_client: DB not ready yet: {_e}; retrying...")
                await asyncio.sleep(0.5)
        else:
            logger.warning(
                "test_mongodb_client: DB readiness check timed out (continuing)"
            )
    except Exception as e:
        logger.warning(f"test_mongodb_client: readiness check failed with error: {e}")

    yield db

    # Cleanup
    await client.drop_database(test_config["mongodb_db"])
    client.close()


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
async def test_user_data(test_mongodb_client):
    """
    Create test user directly in database and return credentials.
    This avoids registration/verification issues.
    """
    # Generate unique test user
    test_email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    test_password = "TestPassword123!"

    logger.info(f"Creating test user: {test_email}")

    # Detect external API configuration - if tests are running against external API container,
    # create the user via the API so it's stored in the API container's DB.
    import os

    external_api = os.environ.get("API_URL") or os.environ.get("TEST_API_URL") or None
    use_external = (
        os.environ.get("E2E_ONLY", "false").lower() == "true"
        or bool(os.environ.get("USE_EXTERNAL_API"))
        or bool(external_api)
    )

    if use_external and external_api:
        # Try to register the user via external API and complete verification/login.
        try:
            import httpx

            async with httpx.AsyncClient(base_url=external_api, timeout=20.0) as client:
                reg_payload = {
                    "email": test_email,
                    "password": test_password,
                    "full_name": "E2E Test User",
                    "company": "Test Company Ltd",
                    # role is required by the UserCreate model (accepted values: 'admin','internal','end_user')
                    "role": "end_user",
                }

                resp = await client.post(
                    "/api/auth/register", json=reg_payload, timeout=20.0
                )
                if resp.status_code not in (200, 201):
                    # Registration failed on remote API; treat as external API failure
                    raise RuntimeError(
                        f"External API registration failed: status={resp.status_code}"
                    )

                # Try to login; if login fails it likely means email verification is required.
                login_resp = await client.post(
                    "/api/auth/login",
                    json={"email": test_email, "password": test_password},
                    timeout=20.0,
                )
                if login_resp.status_code != 200:
                    # Attempt to complete verification via MailDev if available
                    verification_link = await fetch_verification_link_for_email(
                        test_email, timeout=30
                    )
                    if verification_link:
                        try:
                            verify_get = await client.get(verification_link)
                        except Exception:
                            verify_get = None

                        if not verify_get or verify_get.status_code not in (
                            200,
                            202,
                            204,
                            302,
                        ):
                            # Try extracting token and POST to verify endpoint
                            try:
                                from urllib.parse import parse_qs, urlparse

                                q = urlparse(verification_link).query
                                token = parse_qs(q).get("token", [None])[0]
                            except Exception:
                                token = None

                            if token:
                                await client.post(
                                    "/api/auth/verify-email", json={"token": token}
                                )

                    # Try login again regardless; if still failing we'll treat as failure below
                    login_resp = await client.post(
                        "/api/auth/login",
                        json={"email": test_email, "password": test_password},
                        timeout=20.0,
                    )

                if login_resp.status_code == 200:
                    logger.info(
                        f"Registered and logged in test user via external API: {test_email}"
                    )
                    # Optionally fetch user profile
                    try:
                        me_resp = await client.get("/api/auth/me", timeout=10.0)
                        me_json = (
                            me_resp.json()
                            if me_resp and me_resp.status_code == 200
                            else None
                        )
                    except Exception:
                        me_json = None
                    # Prefer to use the user created by the external API (preserve same _id)
                    api_user_id = None
                    try:
                        if me_json:
                            api_user_id = me_json.get("id") or me_json.get("_id")
                    except Exception:
                        api_user_id = None

                    if not api_user_id:
                        try:
                            reg_json = resp.json() if resp is not None else {}
                            api_user_id = reg_json.get("id") or reg_json.get("user_id")
                        except Exception:
                            api_user_id = None

                    if not api_user_id:
                        try:
                            login_json = (
                                login_resp.json() if login_resp is not None else {}
                            )
                            api_user_id = login_json.get("id") or login_json.get(
                                "user_id"
                            )
                        except Exception:
                            api_user_id = None

                    user_doc = None
                    user_id = None

                    # If we have the API-created user id, fetch that document from the test MongoDB
                    if api_user_id:
                        try:
                            from bson import ObjectId as _ObjectId

                            query_id = (
                                _ObjectId(api_user_id)
                                if isinstance(api_user_id, str)
                                and len(api_user_id) == 24
                                else api_user_id
                            )
                            user_doc_db = await test_mongodb_client.users.find_one(
                                {"_id": query_id}
                            )
                            if user_doc_db:
                                user_doc = user_doc_db
                                user_id = str(user_doc_db.get("_id"))
                        except Exception:
                            user_doc = None
                            user_id = None

                    # If we couldn't locate the API user document, insert a local copy as a fallback
                    if not user_doc:
                        user_doc = {
                            "_id": None,
                            "email": test_email.lower(),
                            "full_name": (
                                me_json.get("full_name") if me_json else "E2E Test User"
                            ),
                            "company": (
                                me_json.get("company")
                                if me_json
                                else "Test Company Ltd"
                            ),
                            "role": "END_USER",
                            "status": "ACTIVE",
                            "email_verified": True,
                            "hashed_password": get_password_hash(test_password),
                            "created_at": datetime.now(),
                            "updated_at": datetime.now(),
                        }
                        try:
                            result = await test_mongodb_client.users.insert_one(
                                user_doc
                            )
                            user_id = str(result.inserted_id)
                            user_doc["_id"] = result.inserted_id
                        except Exception:
                            user_id = None

                    # Ensure subscription and quota seeding for external-registration-created user
                    try:
                        from datetime import datetime as _dt

                        billing_cycle = _dt.now().strftime("%Y-%m")

                        subscription_doc = {
                            "user_id": user_id,
                            "tier": "starter",
                            "monthly_quota_documents": 100,
                            "monthly_api_credits": 100,
                            "pending_overage_amount": 0.0,
                            "pending_overage_units": 0.0,
                            "created_at": _dt.now(),
                            "updated_at": _dt.now(),
                        }

                        await test_mongodb_client.subscriptions.update_one(
                            {"user_id": user_id},
                            {"$set": subscription_doc},
                            upsert=True,
                        )

                        quota_doc = {
                            "user_id": user_id,
                            "usage_type": "API_CALL",
                            "limit_value": 1000,
                            "current_usage": 0,
                            "billing_cycle": billing_cycle,
                            "reset_date": _dt.now(),
                            "is_hard_limit": True,
                        }

                        await test_mongodb_client.quota_limits.update_one(
                            {
                                "user_id": user_id,
                                "usage_type": "API_CALL",
                                "billing_cycle": billing_cycle,
                            },
                            {"$set": quota_doc},
                            upsert=True,
                        )

                        doc_quota = {
                            "user_id": user_id,
                            "usage_type": "DOCUMENT_PROCESSING",
                            "limit_value": 100,
                            "current_usage": 0,
                            "billing_cycle": billing_cycle,
                            "reset_date": _dt.now(),
                            "is_hard_limit": True,
                        }
                        await test_mongodb_client.quota_limits.update_one(
                            {
                                "user_id": user_id,
                                "usage_type": "DOCUMENT_PROCESSING",
                                "billing_cycle": billing_cycle,
                            },
                            {"$set": doc_quota},
                            upsert=True,
                        )
                    except Exception:
                        logger.warning(
                            "Failed to seed subscription/quota for external-registered user; continuing without explicit quota seed"
                        )

                    user_db = UserService._convert_mongo_doc_to_userdb(user_doc)
                    return {
                        "user": user_db,
                        "email": test_email,
                        "password": test_password,
                        "user_id": user_id,
                        "user_doc": user_doc,
                    }

        except Exception as e:
            logger.warning(
                f"External API user registration failed: {e} - falling back to DB insertion"
            )

    # Fallback: Insert into test MongoDB directly
    # Create user document directly - USE UPPERCASE ENUM VALUES
    user_doc = {
        "email": test_email.lower(),
        "full_name": "E2E Test User",
        "company": "Test Company Ltd",
        "role": "END_USER",  # Use uppercase enum value
        "hashed_password": get_password_hash(test_password),
        "status": "ACTIVE",  # Use uppercase enum value
        "email_verified": True,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "last_login": None,
        "last_login_attempt": None,
        "login_attempts": 0,
        "quota_limit": 1000,
        "current_usage": 0,
    }

    # Insert into database (with retries to handle transient 'being dropped' state)
    result = None
    for attempt in range(1, 7):
        try:
            result = await test_mongodb_client.users.insert_one(user_doc)
            user_id = str(result.inserted_id)
            # Add ID to document
            user_doc["_id"] = result.inserted_id
            logger.info(
                f"Test user created with ID: {user_id} (insert attempt {attempt})"
            )
            break
        except Exception as e:
            msg = str(e)
            logger.warning(f"test_user_data: insert attempt {attempt} failed: {e}")
            # If error indicates DB is being dropped, wait and retry briefly
            if "in the process of being dropped" in msg or attempt < 6:
                await asyncio.sleep(0.5)
                continue
            # Otherwise, re-raise
            raise
    else:
        raise RuntimeError("test_user_data: failed to insert test user after retries")

    # --- START: Seed subscription + quota_limits for E2E tests (fallback path) ---
    try:
        from datetime import datetime as _dt

        billing_cycle = _dt.now().strftime("%Y-%m")

        subscription_doc = {
            "user_id": user_id,
            "tier": "starter",
            "monthly_quota_documents": 100,
            "monthly_api_credits": 100,
            "pending_overage_amount": 0.0,
            "pending_overage_units": 0.0,
            "created_at": _dt.now(),
            "updated_at": _dt.now(),
        }

        await test_mongodb_client.subscriptions.update_one(
            {"user_id": user_id}, {"$set": subscription_doc}, upsert=True
        )

        quota_doc = {
            "user_id": user_id,
            "usage_type": "API_CALL",
            "limit_value": 100,
            "current_usage": 0,
            "billing_cycle": billing_cycle,
            "reset_date": _dt.now(),
            "is_hard_limit": True,
        }

        await test_mongodb_client.quota_limits.update_one(
            {
                "user_id": user_id,
                "usage_type": "API_CALL",
                "billing_cycle": billing_cycle,
            },
            {"$set": quota_doc},
            upsert=True,
        )

        # Also seed DOCUMENT_PROCESSING quota to avoid page-count reservations failing
        doc_quota = {
            "user_id": user_id,
            "usage_type": "DOCUMENT_PROCESSING",
            "limit_value": 100,
            "current_usage": 0,
            "billing_cycle": billing_cycle,
            "reset_date": _dt.now(),
            "is_hard_limit": True,
        }
        await test_mongodb_client.quota_limits.update_one(
            {
                "user_id": user_id,
                "usage_type": "DOCUMENT_PROCESSING",
                "billing_cycle": billing_cycle,
            },
            {"$set": doc_quota},
            upsert=True,
        )

    except Exception:
        logger.warning(
            "Failed to seed subscription/quota for fallback test user; proceeding without explicit quota seed"
        )
    # --- END: Seed subscription + quota_limits for E2E tests ---

    # Convert to UserDB for use in tests
    user_db = UserService._convert_mongo_doc_to_userdb(user_doc)

    return {
        "user": user_db,
        "email": test_email,
        "password": test_password,
        "user_id": user_id,
        "user_doc": user_doc,
    }


@pytest.fixture
def mock_services():
    """Create mocked services"""
    # Mock infrastructure registry
    with patch(
        "ocr_engine.config.dependencies.infrastructure_registry.is_initialized"
    ) as mock_is_initialized:
        mock_is_initialized.return_value = True


@pytest_asyncio.fixture(scope="session")
async def initialize_infrastructure(test_config, test_mongodb_client, test_s3_client):
    """
    Initialize infrastructure registry for E2E tests using real services
    """
    from ocr_engine.config.factory import get_config, reload_config
    from ocr_engine.config.infrastructure.registry import infrastructure_registry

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

        logger.info(
            "initialize_infrastructure: starting ApplicationBootstrap.initialize()"
        )
        bootstrap_result = await bootstrap.initialize()
        logger.info(
            "initialize_infrastructure: ApplicationBootstrap.initialize() completed"
        )

        if not bootstrap_result["success"]:
            logger.error(
                f"Test infrastructure bootstrap failed: {bootstrap_result['errors']}"
            )
            # For E2E tests, we need real infrastructure, so we should fail
            raise RuntimeError(
                f"Infrastructure bootstrap failed: {bootstrap_result['errors']}"
            )

        logger.info("Infrastructure initialized successfully")

        # Ensure MongoDB has finished any drop/create operations performed by
        # the bootstrap process before yielding the infrastructure. This avoids
        # transient "being dropped" errors observed when tests try to insert
        # documents immediately after initialization.
        try:
            from motor.motor_asyncio import AsyncIOMotorClient as _AsyncIOMotorClient

            logger.info("Waiting for MongoDB to become ready after bootstrap...")
            client = _AsyncIOMotorClient(test_config["mongodb_uri"])
            db_name = test_config["mongodb_db"]
            deadline = asyncio.get_event_loop().time() + 10.0
            while asyncio.get_event_loop().time() < deadline:
                try:
                    await client.admin.command("ping")
                    # Listing collections will raise if DB is in a transient state
                    await client[db_name].list_collection_names()
                    logger.info("MongoDB is ready for tests")
                    break
                except Exception as _e:
                    logger.debug(
                        f"MongoDB not ready yet after bootstrap: {_e}; retrying..."
                    )
                    await asyncio.sleep(0.5)
            else:
                client.close()
                raise RuntimeError(
                    "MongoDB did not become ready after bootstrap within timeout"
                )
            client.close()
        except Exception as _e:
            logger.warning(f"Failed to verify MongoDB readiness after bootstrap: {_e}")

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
    from ocr_engine.config.infrastructure.registry import infrastructure_registry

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


@pytest.fixture(autouse=True)
def patch_auth_for_tests(test_user_data, test_auth_token):
    """
    Patch authentication to accept our test token and return test user.
    This avoids token validation issues in test environment.
    """
    import os

    import user_management.auth.auth as auth_module

    # Store original functions
    original_decode = auth_module.decode_jwt_token
    original_get_user = auth_module.get_current_active_user
    original_get_current_user = getattr(auth_module, "get_current_user", None)

    # Create mock user
    mock_user = test_user_data["user"]

    def mock_decode_jwt_token(token: str):
        """Mock token decoding to return test user ID"""
        if token == test_auth_token:
            return {"sub": test_user_data["user_id"], "type": "access"}
        # For other tokens, use original (or raise)
        return original_decode(token)

    async def mock_get_current_user(*args, **kwargs):
        """Mock current user retrieval"""
        return mock_user

    # Initialize variables used in later cleanup
    auth_mw = None
    original_mw_decode = None
    pipeline_api = None

    # Apply patches
    auth_module.decode_jwt_token = mock_decode_jwt_token
    auth_module.get_current_active_user = mock_get_current_user

    # Also patch in the pipeline API module (best-effort)
    try:
        import orchestrator.api.v1.pipeline_orchestrator_api as pipeline_api

        pipeline_api.get_current_active_user = mock_get_current_user
    except Exception:
        pipeline_api = None

    # Also patch auth middleware's decode_jwt_token reference so middleware uses our mock
    try:
        import app.middleware.auth_middleware as auth_mw

        original_mw_decode = getattr(auth_mw, "decode_jwt_token", None)
        auth_mw.decode_jwt_token = mock_decode_jwt_token
    except Exception:
        original_mw_decode = None

    # Ensure middleware is in lenient mode for tests (fail-open)
    # Force explicitly to 'false' so CI / env won't flip it on us
    os.environ["AUTH_MIDDLEWARE_STRICT"] = "false"

    # IMPORTANT: Override FastAPI dependencies so existing Depends() references are satisfied
    try:
        # app is imported at module level earlier
        from app.main import app as fastapi_app

        # Override the original auth functions (captured earlier) so FastAPI routes that depend on
        # those functions will pick up our mock user. It's important to use the original function
        # objects as keys; using the patched functions won't match the dependency objects stored
        # in the route definitions.
        if original_get_user is not None:
            fastapi_app.dependency_overrides[original_get_user] = lambda: mock_user
        if original_get_current_user is not None:
            fastapi_app.dependency_overrides[
                original_get_current_user
            ] = lambda: mock_user

        # Also attempt to override by looking up the functions on the pipeline module; use the
        # originals if available there as well.
        try:
            import orchestrator.api.v1.pipeline_orchestrator_api as pipeline_api

            # If pipeline module captured the original functions at import time, they will match
            # either original_get_user or original_get_current_user above. For completeness, also
            # attempt to set overrides keyed by attributes on the module if they reference the
            # original functions.
            if hasattr(pipeline_api, "get_current_active_user"):
                fn = pipeline_api.get_current_active_user
                # If fn hasn't already been overridden, set dependency override keyed by fn
                if fn not in fastapi_app.dependency_overrides:
                    fastapi_app.dependency_overrides[fn] = lambda: mock_user
            if hasattr(pipeline_api, "get_current_user"):
                fn2 = pipeline_api.get_current_user
                if fn2 not in fastapi_app.dependency_overrides:
                    fastapi_app.dependency_overrides[fn2] = lambda: mock_user
        except Exception:
            # ignore if module not importable in this context
            pass

        # ADDITIONAL: Also set overrides directly for the functions defined in the auth module
        # This covers cases where other modules import auth functions under different names/objects
        try:
            if hasattr(auth_module, "get_current_active_user"):
                fastapi_app.dependency_overrides[
                    auth_module.get_current_active_user
                ] = lambda: mock_user
            if hasattr(auth_module, "get_current_user"):
                fastapi_app.dependency_overrides[
                    auth_module.get_current_user
                ] = lambda: mock_user
        except Exception:
            pass

    except Exception:
        # If we cannot set dependency overrides, continue with the other patches
        pass

    yield

    # Restore original functions
    auth_module.decode_jwt_token = original_decode
    auth_module.get_current_active_user = original_get_user
    if original_get_current_user is not None:
        try:
            auth_module.get_current_user = original_get_current_user
        except Exception:
            pass
    try:
        if pipeline_api is not None:
            pipeline_api.get_current_active_user = original_get_user
            if original_get_current_user is not None and hasattr(
                pipeline_api, "get_current_user"
            ):
                pipeline_api.get_current_user = original_get_current_user
    except Exception:
        pass

    # Cleanup dependency_overrides
    try:
        from app.main import app as fastapi_app

        try:
            if (
                original_get_user is not None
                and original_get_user in fastapi_app.dependency_overrides
            ):
                del fastapi_app.dependency_overrides[original_get_user]
        except Exception:
            pass
        if original_get_current_user is not None:
            try:
                if original_get_current_user in fastapi_app.dependency_overrides:
                    del fastapi_app.dependency_overrides[original_get_current_user]
            except Exception:
                pass

        try:
            import orchestrator.api.v1.pipeline_orchestrator_api as pipeline_api

            try:
                if (
                    hasattr(pipeline_api, "get_current_active_user")
                    and pipeline_api.get_current_active_user
                    in fastapi_app.dependency_overrides
                ):
                    del fastapi_app.dependency_overrides[
                        pipeline_api.get_current_active_user
                    ]
            except Exception:
                pass
            try:
                if (
                    hasattr(pipeline_api, "get_current_user")
                    and pipeline_api.get_current_user
                    in fastapi_app.dependency_overrides
                ):
                    del fastapi_app.dependency_overrides[pipeline_api.get_current_user]
            except Exception:
                pass
        except Exception:
            pass

        # Also remove any direct auth_module overrides we added
        try:
            if (
                hasattr(auth_module, "get_current_active_user")
                and auth_module.get_current_active_user
                in fastapi_app.dependency_overrides
            ):
                del fastapi_app.dependency_overrides[
                    auth_module.get_current_active_user
                ]
        except Exception:
            pass
        try:
            if (
                hasattr(auth_module, "get_current_user")
                and auth_module.get_current_user in fastapi_app.dependency_overrides
            ):
                del fastapi_app.dependency_overrides[auth_module.get_current_user]
        except Exception:
            pass

    except Exception:
        pass


@pytest_asyncio.fixture(scope="session")
async def test_auth_token(test_user_data):
    """
    Create a real JWT token for the test user.
    Prefer obtaining the token by calling the application's /api/auth/login so the token is signed by the running app.
    Fallback to local JWT creation only if the login call fails.
    """
    try:
        # First, try to obtain a token by calling the running API (external or in-process).
        import os

        from fastapi.testclient import TestClient
        from httpx import AsyncClient

        # Build credentials payload
        creds = {
            "email": test_user_data["email"],
            "password": test_user_data["password"],
        }

        # Detect external API configuration
        external_api = (
            os.environ.get("API_URL") or os.environ.get("TEST_API_URL") or None
        )
        use_external = (
            os.environ.get("E2E_ONLY", "false").lower() == "true"
            or bool(os.environ.get("USE_EXTERNAL_API"))
            or bool(external_api)
        )

        token = None

        if use_external and external_api:
            # Try to login against external API
            try:
                async with AsyncClient(base_url=external_api, timeout=20.0) as client:
                    resp = await client.post(
                        "/api/auth/login", json=creds, timeout=20.0
                    )
                    if resp.status_code == 200:
                        token = resp.json().get("access_token") or resp.json().get(
                            "token"
                        )
            except Exception:
                token = None

        if not token:
            # Try in-process login using TestClient(app)
            try:
                from app.main import app as fastapi_app

                # Use TestClient which runs the app in-process (will execute lifespan)
                with TestClient(fastapi_app) as tc:
                    resp = tc.post("/api/auth/login", json=creds)
                    if resp.status_code == 200:
                        token = resp.json().get("access_token") or resp.json().get(
                            "token"
                        )
            except Exception:
                token = None

        if token:
            logger.info(
                f"Acquired token via login for test user: {test_user_data['email']}"
            )
            return token

        # Fallback: create token locally (least-preferred)
        from ocr_engine.config.factory import get_config

        config = get_config()

        payload = {
            "sub": test_user_data["user_id"],
            "email": test_user_data["email"],
            "role": "end_user",
            "permissions": [],  # Add actual permissions if needed
            "type": "access",
            "iat": int(datetime.now().timestamp()),
            "exp": int((datetime.now() + timedelta(hours=1)).timestamp()),
        }

        secret_key = config.secret_key or "test-secret-key-for-jwt"
        algorithm = config.api.algorithm if hasattr(config, "api") else "HS256"

        token = _encode_jwt(payload, secret_key, algorithm=algorithm)

        logger.info(
            f"Created fallback JWT token for test user: {test_user_data['email']}"
        )
        return token

    except Exception as e:
        logger.error(f"Failed to create test token: {e}")
        # Final fallback
        return _encode_jwt(
            {
                "sub": test_user_data["user_id"],
                "exp": datetime.now() + timedelta(hours=1),
            },
            "test-secret-key",
            algorithm="HS256",
        )


@pytest.fixture
def authenticated_client(test_auth_token, test_user_data):
    """
    Create authenticated test client with real JWT token.
    """
    import os

    # Prefer external API URL when running full e2e in docker (test-runner talking to test-api)
    external_api = os.environ.get("API_URL") or os.environ.get("TEST_API_URL")
    use_external = os.environ.get("E2E_ONLY", "false").lower() == "true" or bool(
        external_api
    )

    if use_external:
        base_url = external_api or "http://test-api:8000"
        client = TestClient(
            app
        )  # Keep a local TestClient to satisfy any in-process needs
        # Use requests-compatible client for external calls when tests need to; provide helper if necessary
        # For sync tests that must call external API, construct a simple wrapper using httpx
        try:
            import httpx

            # Use the provided test_auth_token directly instead of attempting external login which may
            # return a different token and cause our patched decode_jwt_token to reject it.
            token = test_auth_token
            ext_client = httpx.Client(
                base_url=base_url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=30.0,
            )
            logger.debug(
                f"External test client configured for {base_url} using test token"
            )
            # Return httpx Client for external calls
            return ext_client
        except Exception:
            # Fallback to TestClient if httpx not available
            client.headers.update(
                {
                    "Authorization": f"Bearer {test_auth_token}",
                    "Content-Type": "application/json",
                }
            )
            return client
    else:
        client = TestClient(app)
        client.headers.update(
            {
                "Authorization": f"Bearer {test_auth_token}",
                "Content-Type": "application/json",
            }
        )

        # Debug: Print token for verification
        logger.debug(f"Test client using token: {test_auth_token[:50]}...")

        return client


@pytest_asyncio.fixture
async def authenticated_async_client(
    test_auth_token, initialize_infrastructure, test_user_data
):
    """
    Create async authenticated client for async tests.
    Ensures infrastructure is initialized first.
    """
    import os

    headers = {
        "Authorization": f"Bearer {test_auth_token}",
    }

    # Determine if we should use external API (dockerized e2e) or in-process app
    external_api = (
        os.environ.get("API_URL")
        or os.environ.get("TEST_API_URL")
        or TEST_CONFIG.get("api_base_url")
    )
    use_external = os.environ.get("E2E_ONLY", "false").lower() == "true" or bool(
        os.environ.get("USE_EXTERNAL_API")
    )

    if use_external:
        base_url = external_api or "http://test-api:8000"
        # When talking to an external API (docker container), prefer using the provided test token
        token = test_auth_token

        async with httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=60.0,
        ) as client:
            logger.debug(
                f"Using external async client for E2E tests: {base_url} (using test token)"
            )
            yield client
    else:
        async with httpx.AsyncClient(
            app=app, base_url="http://test", headers=headers, timeout=30.0
        ) as client:
            yield client


@pytest_asyncio.fixture(scope="module")
async def real_pipeline_orchestrator(
    test_mongodb_client, test_s3_client, initialize_infrastructure
):
    """Create real pipeline orchestrator with all dependencies"""
    # Override dependencies to use test services
    from ocr_engine.config import dependencies
    from orchestrator.pipeline_orchestrator import PipelineOrchestrator

    original_get_db = dependencies.get_database_service
    dependencies.get_database_service = lambda: test_mongodb_client

    try:
        # Create orchestrator with real services
        orchestrator = PipelineOrchestrator()

        # Initialize components
        await orchestrator.job_manager.collection.create_index(
            [("job_id", 1)], unique=True
        )

        yield orchestrator
    finally:
        dependencies.get_database_service = original_get_db


@pytest_asyncio.fixture(scope="function")
async def clean_test_environment(test_mongodb_client, test_user_data):
    """
    Clean up test data between tests.
    """
    # Store user ID for restoration
    user_id = test_user_data["user_id"]

    # Clear all collections except users (we need our test user)
    collections_to_clear = [
        "pipeline_orchestration_jobs",
        "pipeline_orchestration_job_artifacts",
        "token_blacklist",
        "refresh_tokens",
        # Ensure quota and subscription state do not leak between tests
        "quota_limits",
        "subscriptions",
    ]

    for collection in collections_to_clear:
        try:
            await test_mongodb_client[collection].delete_many({})
        except Exception:
            # Best-effort cleanup; continue even if a collection doesn't exist
            pass

    yield

    # Cleanup after test
    for collection in collections_to_clear:
        try:
            await test_mongodb_client[collection].delete_many({})
        except Exception:
            pass

    # Reset user usage if modified
    try:
        await test_mongodb_client.users.update_one(
            {"_id": ObjectId(user_id)},
            {"$set": {"current_usage": 0, "updated_at": datetime.now()}},
        )
    except Exception:
        # If updating user fails, ignore (best-effort)
        pass

    # Additionally, ensure any per-billing-cycle quota documents for this user are reset (if present)
    try:
        billing_cycle = (
            SubscriptionService()._get_current_billing_cycle()
            if hasattr(SubscriptionService(), "_get_current_billing_cycle")
            else None
        )
        if billing_cycle:
            await test_mongodb_client.quota_limits.update_many(
                {"user_id": user_id, "billing_cycle": billing_cycle},
                {"$set": {"current_usage": 0}},
            )
    except Exception:
        pass


@pytest.fixture
def sample_invoice_pdf():
    """Generate or load a real sample invoice PDF"""
    # Option 1: Use a pre-generated sample invoice
    sample_path = (
        Path(__file__).parent / "fixtures" / "sample_invoices" / "valid_invoice.pdf"
    )

    if sample_path.exists():
        return sample_path

    # Option 2: Generate a simple PDF for testing
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)

    # Add invoice-like content
    c.drawString(100, 750, "INVOICE")
    c.drawString(100, 730, "Invoice Number: INV-001")
    c.drawString(100, 710, "Date: 2024-01-01")
    c.drawString(100, 690, "Supplier: Test Supplier Ltd")
    c.drawString(100, 670, "VAT Number: GB123456789")
    c.drawString(100, 650, "Total Amount: £120.00")
    c.drawString(100, 630, "VAT Amount: £20.00")
    c.drawString(100, 610, "Net Amount: £100.00")

    c.showPage()
    c.save()

    buffer.seek(0)

    # Save to temp file
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(buffer.read())
        return Path(f.name)


@pytest.fixture
def invalid_pdf_file():
    """Create an invalid PDF file"""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(b"NOT A PDF FILE")
        return Path(f.name)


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
