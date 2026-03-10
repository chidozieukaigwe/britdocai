import asyncio
import logging
from typing import Any, Dict

from motor.motor_asyncio import AsyncIOMotorClient as AsyncMongoClient

from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry

# Note: We standardize on Motor (async) client for DB. Motor's `close()` is synchronous.
# Avoid complex awaitable-detection logic; call close() synchronously and handle exceptions.

logger = logging.getLogger(__name__)


class DatabaseInitializer(ComponentInitializer):
    """MongoDB infrastructure initializer - ONLY sets up connection"""

    def __init__(self, config):
        super().__init__(config)
        self._client = None  # Store client instance locally with underscore
        self._database = None  # Store database instance locally with underscore

    async def initialize(self) -> Dict[str, Any]:
        """Initialize MongoDB connection ONLY"""
        try:
            logger.info(
                f"Initializing MongoDB connection to {self.config.database_name}"
            )

            # Defensive coercion of numeric configuration values to avoid test-mock issues
            try:
                max_pool = int(getattr(self.config, "max_pool_size", 100))
            except Exception:
                max_pool = 100
            try:
                min_pool = int(getattr(self.config, "min_pool_size", 10))
            except Exception:
                min_pool = 10
            try:
                max_idle = int(getattr(self.config, "max_idle_time_ms", 30000))
            except Exception:
                max_idle = 30000
            try:
                max_attempts = int(getattr(self.config, "mongo_init_retries", 30))
            except Exception:
                max_attempts = 30

            # Create async MongoDB client
            self._client = AsyncMongoClient(
                self.config.uri,
                maxPoolSize=max_pool,
                minPoolSize=min_pool,
                maxIdleTimeMS=max_idle,
            )

            # Test connection - use await with async client
            # When running with a replica set the server may take a moment to elect a primary.
            # Add a bounded retry loop with a short sleep to wait for the primary to be available.
            attempt = 0
            last_exc = None
            while attempt < max_attempts:
                try:
                    await self._client.admin.command("ping")
                    # Success
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    attempt += 1
                    wait_secs = min(1 + attempt * 0.2, 5)
                    logger.debug(
                        f"Mongo ping attempt {attempt}/{max_attempts} failed: {exc}; retrying in {wait_secs:.1f}s"
                    )
                    try:
                        await asyncio.sleep(wait_secs)
                    except Exception:
                        pass

            if last_exc is not None:
                # If we couldn't reach the server as primary, log and return failure
                logger.error(
                    f"Failed to ping MongoDB after {max_attempts} attempts: {last_exc}"
                )
                return {
                    "success": False,
                    "message": f"MongoDB initialization failed: {last_exc}",
                    "error": str(last_exc),
                }

            # Get database reference
            self._database = self._client[self.config.database_name]

            # TEST-SAFE: Optionally clean the test database on startup to ensure
            # deterministic test runs. This only runs when the environment
            # appears to be a testing environment and the database name looks
            # test-like. We guard heavily to avoid accidental production data
            # loss.
            try:
                import os

                env_app = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "")).lower()
                clean_flag = os.getenv("CLEAN_TEST_DB", "false").lower() == "true"
                db_name_lower = (self.config.database_name or "").lower()

                should_clean = False
                # Only clean when explicitly requested or when running in a 'testing'
                # environment with a database name that contains 'test' or endswith '_test'.
                if env_app == "testing" and (
                    clean_flag
                    or db_name_lower.endswith("_test")
                    or "test" in db_name_lower
                ):
                    should_clean = True

                if should_clean:
                    logger.info(
                        f"TEST-SAFE: cleaning test database '{self.config.database_name}' as part of bootstrap"
                    )
                    try:
                        # Motor's drop_database is awaitable
                        await self._client.drop_database(self.config.database_name)
                        # Re-acquire new database reference after drop
                        self._database = self._client[self.config.database_name]
                        logger.info(
                            f"Test database '{self.config.database_name}' dropped and re-created (empty)"
                        )
                    except Exception as drop_err:
                        logger.warning(
                            f"Failed to drop test database '{self.config.database_name}': {drop_err}"
                        )
            except Exception:
                # Defensive: don't let cleanup failures block startup; log and continue
                logger.debug(
                    "Test-database cleanup step skipped or failed", exc_info=True
                )

            # Create indexes
            await self._create_indexes(self._database)

            # Store in registry
            infrastructure_registry.register("mongodb_client", self._client)
            infrastructure_registry.register("mongodb_database", self._database)

            self.initialized = True
            logger.info(
                f"MongoDB connection established to '{self.config.database_name}'"
            )

            return {
                "success": True,
                "message": f"MongoDB connected to {self.config.database_name}",
                "database": self.config.database_name,
            }

        except Exception as e:
            logger.error(f"Failed to initialize MongoDB: {str(e)}")
            return {
                "success": False,
                "message": f"MongoDB initialization failed: {str(e)}",
                "error": str(e),
            }

    async def _create_indexes(self, database):
        """Create necessary database indexes"""
        try:
            # Get documents collection
            documents = database.documents

            # Create indexes using async methods
            async def _create_with_retry(
                coro_func, *cargs, max_attempts: int = 10, **ckw
            ):
                """Attempt an index creation with retries for transient DB drop state."""
                attempt = 0
                last_exc = None
                while attempt < max_attempts:
                    try:
                        await coro_func(*cargs, **ckw)
                        return True
                    except Exception as ie:
                        last_exc = ie
                        # Detect MongoDB drop-in-progress transient error by code or name
                        code = getattr(ie, "code", None)
                        name = getattr(ie, "name", None)
                        msg = str(ie)
                        if (
                            code == 215
                            or "DatabaseDropPending" in msg
                            or "database is in the process of being dropped" in msg
                        ):
                            attempt += 1
                            wait = min(0.2 * attempt, 2.0)
                            logger.debug(
                                f"Index creation transient error (attempt {attempt}/{max_attempts}): {ie}; retrying in {wait}s"
                            )
                            try:
                                await asyncio.sleep(wait)
                            except Exception:
                                pass
                            continue
                        # Non-transient error - re-raise
                        raise
                # If we exited loop without success, raise last exception
                if last_exc:
                    raise last_exc
                return False

            await _create_with_retry(documents.create_index, "document_id", unique=True)
            await _create_with_retry(documents.create_index, "status")
            await _create_with_retry(documents.create_index, "created_at")
            await _create_with_retry(documents.create_index, "user_id")

            # quota_limits: ensure a unique compound index to prevent duplicate entries per billing cycle
            try:
                quota_limits = database.quota_limits
                await _create_with_retry(
                    quota_limits.create_index,
                    [("user_id", 1), ("usage_type", 1), ("billing_cycle", 1)],
                    unique=True,
                    name="uq_quota_user_usage_cycle",
                )
            except Exception as qi_err:
                logger.warning(f"Failed to create quota_limits index: {qi_err}")

            # billing_invoices: useful indexes for webhook lookups and reporting
            try:
                billing_invoices = database.billing_invoices
                await _create_with_retry(
                    billing_invoices.create_index, "invoice_number", unique=True
                )
                # Prevent duplicate invoices for the same user and billing cycle
                await _create_with_retry(
                    billing_invoices.create_index,
                    [("user_id", 1), ("billing_cycle", 1)],
                    unique=True,
                    name="uq_invoice_user_cycle",
                )
                await _create_with_retry(billing_invoices.create_index, "user_id")
                await _create_with_retry(billing_invoices.create_index, "status")
                await _create_with_retry(billing_invoices.create_index, "created_at")
            except Exception as bi_err:
                logger.warning(f"Failed to create billing_invoices indexes: {bi_err}")

            logger.debug("Database indexes created")

        except Exception as e:
            logger.warning(f"Failed to create database indexes: {str(e)}")

    # In database.py, update the shutdown method:
    async def shutdown(self):
        """Close MongoDB connection safely"""
        try:
            # Get client from any available source
            client_to_close = None

            # 1. Try registry first
            registry_client = infrastructure_registry.get("mongodb_client")
            if registry_client:
                client_to_close = registry_client

            # 2. If not in registry, try local reference
            if not client_to_close and self._client:
                client_to_close = self._client

            # 3. Only close if we have a valid client that's not None
            if client_to_close is not None:
                # Check if it has a close method
                if hasattr(client_to_close, "close") and callable(
                    client_to_close.close
                ):
                    try:
                        # Attempt to call close(). It may be sync (Motor) or async (mocks/tests).
                        close_result = None
                        try:
                            close_result = client_to_close.close()
                        except Exception as call_err:
                            # If calling close() itself raises, log and continue
                            logger.warning(f"Error during MongoDB close: {call_err}")
                        else:
                            # If close() returned an awaitable/coroutine, await it to trigger exceptions
                            if close_result is not None and hasattr(
                                close_result, "__await__"
                            ):
                                try:
                                    await close_result
                                except Exception as await_err:
                                    logger.warning(
                                        f"Error during MongoDB close: {await_err}"
                                    )
                            else:
                                # close() was synchronous and succeeded
                                logger.info("MongoDB connection closed")
                    except Exception as close_error:
                        # Catch any unexpected errors and log as warning
                        logger.warning(f"Error during MongoDB close: {close_error}")
                else:
                    logger.warning(
                        f"MongoDB client doesn't have a close method: {type(client_to_close)}"
                    )
            else:
                logger.debug(
                    "No MongoDB client found to close - already closed or never initialized"
                )

        except AttributeError as e:
            logger.debug(f"MongoDB client already closed or invalid: {e}")
        except Exception as e:
            # Log but don't crash during shutdown
            logger.debug(f"Non-critical error during MongoDB shutdown: {str(e)}")
        finally:
            # Always clear references
            self._client = None
            self._database = None
            self.initialized = False

    async def health_check(self) -> Dict[str, Any]:
        """Check MongoDB infrastructure health"""
        try:
            # Try multiple ways to get the client
            client = None

            # 1. Try registry
            registry_client = infrastructure_registry.get("mongodb_client")
            if registry_client:
                client = registry_client

            # 2. Try local reference
            if not client and self._client:
                client = self._client

            if not client:
                return {"healthy": False, "message": "MongoDB client not initialized"}

            # Test connection
            await client.admin.command("ping")

            return {
                "healthy": True,
                "message": "MongoDB infrastructure is healthy",
                "database": self.config.database_name,
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"MongoDB health check failed: {str(e)}",
                "error": str(e),
            }
