from __future__ import annotations

import os
import asyncio
from contextlib import asynccontextmanager

import pytest
import pytest_asyncio
import httpx
from motor.motor_asyncio import AsyncIOMotorClient
from typing import Optional

# Ensure tests use the same test DB as E2E fixtures by default
MONGODB_URI = os.environ.get('MONGODB_URI', 'mongodb://test-mongodb:27017')
MONGODB_DB = os.environ.get('MONGODB_DB', 'ocr_test')

# Import fastapi app for in-process testing
try:
    from app.main import app as fastapi_app
except Exception:
    fastapi_app = None


@asynccontextmanager
async def get_test_client(token: Optional[str] = None, external_base: Optional[str] = None):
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
        headers['Authorization'] = f'Bearer {token}'

    if external_base:
        async with httpx.AsyncClient(base_url=external_base, headers=headers, timeout=60.0) as client:
            yield client
    else:
        # Use in-process app if available
        if fastapi_app is None:
            raise RuntimeError("FastAPI app not importable for in-process integration tests")
        async with httpx.AsyncClient(app=fastapi_app, base_url="http://test", headers=headers, timeout=60.0) as client:
            yield client


@pytest_asyncio.fixture(scope='session')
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
        await db.billing_invoices.create_index([('invoice_number', 1)], unique=True)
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
def get_test_client_sync(token: Optional[str] = None, external_base: Optional[str] = None):
    """Return an asynccontextmanager suitable for `async with` in tests.

    Example:
        async with get_test_client_sync(token) as client:
            ...
    """
    return get_test_client(token=token, external_base=external_base)


# Backwards-compat alias used by some tests
get_test_client = get_test_client_sync
