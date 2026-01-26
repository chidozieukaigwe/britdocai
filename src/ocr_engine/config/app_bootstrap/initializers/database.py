from typing import Dict, Any
import logging
from motor.motor_asyncio import AsyncIOMotorClient as AsyncMongoClient
from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry

logger = logging.getLogger(__name__)


class DatabaseInitializer(ComponentInitializer):
    """MongoDB infrastructure initializer - ONLY sets up connection"""

    async def initialize(self) -> Dict[str, Any]:
        """Initialize MongoDB connection ONLY"""
        try:
            logger.info(f"Initializing MongoDB connection to {self.config.database_name}")

            # Create async MongoDB client
            client = AsyncMongoClient(
                self.config.uri,
                maxPoolSize=self.config.max_pool_size,
                minPoolSize=self.config.min_pool_size,
                maxIdleTimeMS=self.config.max_idle_time_ms
            )

            # Test connection - use await with async client
            await client.admin.command('ping')

            # Get database reference
            database = client[self.config.database_name]

            # Create indexes
            await self._create_indexes(database)

            # Store in registry
            infrastructure_registry.register("mongodb_client", client)
            infrastructure_registry.register("mongodb_database", database)

            self.initialized = True
            logger.info(f"MongoDB connection established to '{self.config.database_name}'")

            return {
                "success": True,
                "message": f"MongoDB connected to {self.config.database_name}",
                "database": self.config.database_name
            }

        except Exception as e:
            logger.error(f"Failed to initialize MongoDB: {str(e)}")
            return {
                "success": False,
                "message": f"MongoDB initialization failed: {str(e)}",
                "error": str(e)
            }

    async def _create_indexes(self, database):
        """Create necessary database indexes"""
        try:
            # Get documents collection
            documents = database.documents

            # Create indexes using async methods
            await documents.create_index("document_id", unique=True)
            await documents.create_index("status")
            await documents.create_index("created_at")
            await documents.create_index("user_id")

            logger.debug("Database indexes created")

        except Exception as e:
            logger.warning(f"Failed to create database indexes: {str(e)}")

    async def shutdown(self):
        """Close MongoDB connection"""
        try:
            client = infrastructure_registry.get("mongodb_client")
            if client:
                await client.close()
                logger.info("MongoDB connection closed")
        except Exception as e:
            logger.error(f"Error closing MongoDB connection: {str(e)}")

    async def health_check(self) -> Dict[str, Any]:
        """Check MongoDB infrastructure health"""
        try:
            client = infrastructure_registry.get("mongodb_client")
            if not client:
                return {"healthy": False, "message": "MongoDB client not initialized"}

            await client.admin.command('ping')

            return {
                "healthy": True,
                "message": "MongoDB infrastructure is healthy",
                "database": self.config.database_name
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"MongoDB health check failed: {str(e)}",
                "error": str(e)
            }