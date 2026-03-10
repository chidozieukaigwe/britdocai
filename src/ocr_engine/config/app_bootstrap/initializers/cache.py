import logging
from typing import Any, Dict

import redis.asyncio as redis

from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry

logger = logging.getLogger(__name__)


class CacheInitializer(ComponentInitializer):
    """Redis infrastructure initializer - ONLY sets up connection"""

    async def initialize(self) -> Dict[str, Any]:
        """Initialize Redis connection ONLY"""
        try:
            logger.info(f"Initializing Redis cache at {self.config.url}")

            # Create Redis connection pool
            pool = redis.ConnectionPool.from_url(
                str(self.config.url),
                max_connections=self.config.max_connections,
                decode_responses=True,
            )

            # Create Redis client
            client = redis.Redis(connection_pool=pool)

            # Test connection
            await client.ping()

            # Store in registry
            infrastructure_registry.register("redis_pool", pool)
            infrastructure_registry.register("redis_client", client)

            # Store config in registry
            infrastructure_registry.register(
                "redis_config",
                {
                    "key_prefix": self.config.key_prefix,
                    "default_ttl": self.config.default_ttl,
                },
            )

            self.initialized = True
            logger.info("Redis cache initialized successfully")

            return {
                "success": True,
                "message": "Redis cache infrastructure ready",
                "url": self.config.url,
                "key_prefix": self.config.key_prefix,
            }

        except Exception as e:
            logger.error(f"Failed to initialize Redis cache: {str(e)}")
            return {
                "success": False,
                "message": f"Redis cache initialization failed: {str(e)}",
                "error": str(e),
            }

    # In cache.py (assuming similar structure)
    # In cache.py - Fixed shutdown method
    async def shutdown(self):
        """Close Redis connection"""
        try:
            # Try registry first
            client = infrastructure_registry.get("redis_client")
            pool = infrastructure_registry.get("redis_pool")

            if client:
                # Use aclose() instead of close() for newer versions
                if hasattr(client, "aclose") and callable(client.aclose):
                    await client.aclose()  # Newer async method
                elif hasattr(client, "close") and callable(client.close):
                    await client.close()  # Older method
                else:
                    logger.warning(
                        f"Redis client doesn't have close/aclose method: {type(client)}"
                    )

                logger.info("Redis client connection closed")

            if pool and hasattr(pool, "disconnect") and callable(pool.disconnect):
                await pool.disconnect()
                logger.info("Redis pool disconnected")

            # Clean up registry
            infrastructure_registry.deregister("redis_client")
            infrastructure_registry.deregister("redis_pool")
            infrastructure_registry.deregister("redis_config")

        except Exception as e:
            logger.error(f"Error closing Redis connection: {str(e)}")

    async def health_check(self) -> Dict[str, Any]:
        """Check Redis infrastructure health"""
        try:
            client = infrastructure_registry.get("redis_client")
            if not client:
                return {"healthy": False, "message": "Redis client not initialized"}

            pong = await client.ping()

            return {
                "healthy": True,
                "message": "Redis infrastructure is healthy",
                "ping": pong,
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"Redis health check failed: {str(e)}",
                "error": str(e),
            }
