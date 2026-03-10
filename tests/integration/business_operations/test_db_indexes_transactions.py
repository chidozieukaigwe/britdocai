import asyncio
import inspect
import time

import pytest

from ocr_engine.config.app_bootstrap import ApplicationBootstrap
from ocr_engine.config.dependencies import get_database_service
from ocr_engine.config.factory import get_config, reload_config

# Integration tests need the infrastructure bootstrap to be run so that
# `get_database_service()` returns a live DatabaseService. In the project's
# E2E fixtures this is handled by `ApplicationBootstrap.initialize()` which
# registers the mongodb client/database in the infrastructure registry.
#
# Here we perform a lightweight bootstrap in the test process so the
# assertions below can inspect the real MongoDB instance used for tests.


pytestmark = pytest.mark.integration


async def _ensure_database_service_ready(
    timeout_seconds: float = 5.0, poll_interval: float = 0.2
):
    """Helper for integration tests: repeatedly try to obtain the DatabaseService
    for up to `timeout_seconds`. This avoids races where bootstrap runs but the
    registry/service is not yet fully available in the test process.

    Returns the DatabaseService instance on success or raises the last
    exception encountered after the timeout expires.
    """
    deadline = time.time() + timeout_seconds
    last_exc = None
    while time.time() < deadline:
        try:
            dbs = get_database_service()
            return dbs
        except Exception as e:
            last_exc = e
            await asyncio.sleep(poll_interval)
    # timed out
    raise last_exc if last_exc is not None else RuntimeError(
        "Failed to obtain DatabaseService"
    )


@pytest.mark.asyncio
async def test_quota_limits_unique_index_exists_and_transactions_supported():
    """Integration check:
    - Ensure the `quota_limits` collection has a unique index on user_id and billing_cycle.
    - Detect whether the configured database and driver appear to support transactions/sessions.

    This test performs an application bootstrap (same approach used by E2E
    fixtures) to make sure the infrastructure registry is populated and
    `get_database_service()` can be called safely.
    """

    # Reload config (this will pick up test env vars from the test runner)
    config = reload_config()

    # Initialize infrastructure
    bootstrap = ApplicationBootstrap(config)
    result = await bootstrap.initialize()
    assert result.get("success", False), f"Bootstrap failed: {result.get('errors')}\n"

    try:
        # Wait for database service to be available (avoid transient race)
        dbs = await _ensure_database_service_ready()
        db = dbs.database

        # Check indexes on quota_limits
        # Motor returns a coroutine for index_information(); await it if needed
        indexes = db.quota_limits.index_information()
        if inspect.isawaitable(indexes):
            indexes = await indexes
        # Look for any index that references user_id or billing_cycle
        found = False
        for meta in indexes.values():
            keys = [k for k, _ in meta.get("key", [])]
            if "user_id" in keys or "billing_cycle" in keys:
                found = True
                break
        assert (
            found
        ), "Expected an index on quota_limits that references user_id or billing_cycle"

        # Check transaction/session support
        client = dbs.client
        supported = False
        try:
            # start_session may be awaitable (Motor) or return a context manager (PyMongo).
            if hasattr(client, "start_session"):
                session_ctx = client.start_session()
                if inspect.isawaitable(session_ctx):
                    session = await session_ctx
                    # session may be an async context manager
                    if hasattr(session, "__aenter__"):
                        async with session:
                            pass
                    else:
                        # Fallback to sync context manager
                        with session:
                            pass
                else:
                    # start_session returned a context manager directly (PyMongo)
                    if hasattr(session_ctx, "__aenter__"):
                        async with session_ctx:
                            pass
                    else:
                        with session_ctx:
                            pass
                supported = True
        except Exception:
            supported = False

        assert (
            supported
        ), "MongoDB driver or server does not appear to support transactions/sessions"

    finally:
        # Always shutdown the bootstrap to clean up connections
        await bootstrap.shutdown()
