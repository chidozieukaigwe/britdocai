from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Optional

import httpx
import pytest
import pytest_asyncio
from motor.motor_asyncio import AsyncIOMotorClient

# Ensure tests use the same test DB as E2E fixtures by default
MONGODB_URI = os.environ.get("MONGODB_URI", "mongodb://test-mongodb:27017")
MONGODB_DB = os.environ.get("MONGODB_DB", "ocr_test")

# Import fastapi app for in-process testing
try:
    from app.main import app as fastapi_app
except Exception:
    fastapi_app = None


# Provide a session-scoped event loop for pytest-asyncio so session fixtures can use async
@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    try:
        yield loop
    finally:
        loop.close()


@asynccontextmanager
async def get_test_client(
    token: Optional[str] = None, external_base: Optional[str] = None
):
    """Async context manager that yields an httpx.AsyncClient for integration tests.

    Usage in tests:
        async with get_test_client(token) as client:
            await client.post(...)

    If `external_base` is provided the client will be an httpx.AsyncClient
    targeting the external URL (useful in Dockerized E2E setups). Otherwise
    it will run the FastAPI app in-process.
    """
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    if external_base:
        async with httpx.AsyncClient(
            base_url=external_base, headers=headers, timeout=60.0
        ) as client:
            yield client
    else:
        # Use in-process app if available
        if fastapi_app is None:
            raise RuntimeError(
                "FastAPI app not importable for in-process integration tests"
            )
        async with httpx.AsyncClient(
            app=fastapi_app, base_url="http://test", headers=headers, timeout=60.0
        ) as client:
            yield client


@pytest_asyncio.fixture(scope="function")
async def test_mongodb_client():
    """Provide a Motor DB client scoped to the integration test session.

    This mirrors the `test_mongodb_client` in `tests/e2e/conftest.py` but keeps
    integration tests self-contained. Tests can import this fixture as `db` or
    request it explicitly.
    """
    client = AsyncIOMotorClient(MONGODB_URI)
    db = client[MONGODB_DB]

    # Ensure indexes used by integration tests exist (best-effort)
    try:
        # Example: ensure invoice_number has unique index if not already created elsewhere
        await db.billing_invoices.create_index([("invoice_number", 1)], unique=True)
    except Exception:
        # Ignore index creation errors in test setup - the tests will surface issues
        pass

    yield db

    # Cleanup after tests
    try:
        await client.drop_database(MONGODB_DB)
    except Exception:
        pass
    client.close()


# Provide a helper shim for tests that previously imported get_test_client from
# tests.integration.conftest. Some tests import it directly; exposing it here
# ensures those imports succeed.
def get_test_client_sync(
    token: Optional[str] = None, external_base: Optional[str] = None
):
    """Return an asynccontextmanager suitable for `async with` in tests.

    Example:
        async with get_test_client_sync(token) as client:
            ...
    """
    return get_test_client(token=token, external_base=external_base)


# Backwards-compat alias used by some tests
# NOTE: do not alias `get_test_client` back to `get_test_client_sync` here —
# that caused a recursion where the sync shim returned the alias which then
# called itself. Tests should import the asynccontextmanager `get_test_client`
# (defined above) or call `get_test_client_sync(...)` if they prefer the shim.
# Keep both names available explicitly where needed, but do not alias them here.
