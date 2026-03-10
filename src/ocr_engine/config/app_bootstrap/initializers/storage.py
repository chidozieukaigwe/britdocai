# bootstrap/initializers/storage.py
import logging
from typing import Any, Dict

import boto3
from botocore.client import Config as AWSConfig
from botocore.exceptions import ClientError

from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry

logger = logging.getLogger(__name__)


class StorageInitializer(ComponentInitializer):
    """Cloud storage infrastructure initializer - ONLY sets up client"""

    async def initialize(self) -> Dict[str, Any]:
        """Initialize cloud storage client ONLY"""
        try:
            logger.info(f"Initializing {self.config.provider.value} storage")

            # Initialize S3 client based on provider
            if self.config.provider.value == "aws":
                client = boto3.client(
                    "s3",
                    aws_access_key_id=self.config.access_key_id,
                    aws_secret_access_key=self.config.secret_access_key,
                    region_name=self.config.region,
                    config=AWSConfig(signature_version="s3v4"),
                )
            elif self.config.provider.value == "local":
                client = boto3.client(
                    "s3",
                    endpoint_url=self.config.endpoint_url,
                    aws_access_key_id=self.config.access_key_id,
                    aws_secret_access_key=self.config.secret_access_key,
                    config=AWSConfig(signature_version="s3v4"),
                )
            else:
                raise ValueError(
                    f"Unsupported storage provider: {self.config.provider.value}"
                )

            # Verify bucket exists
            await self._ensure_bucket_exists(client)

            # Store in registry
            infrastructure_registry.register("storage_client", client)
            infrastructure_registry.register(
                "storage_config",
                {
                    "bucket_name": self.config.bucket_name,
                    "provider": self.config.provider.value,
                    "max_file_size_mb": self.config.max_file_size_mb,
                },
            )

            self.initialized = True
            logger.info(f"Storage initialized for bucket '{self.config.bucket_name}'")

            return {
                "success": True,
                "message": f"{self.config.provider.value} storage infrastructure ready",
                "provider": self.config.provider.value,
                "bucket": self.config.bucket_name,
            }

        except Exception as e:
            logger.error(f"Failed to initialize storage: {str(e)}")
            return {
                "success": False,
                "message": f"Storage initialization failed: {str(e)}",
                "error": str(e),
            }

    async def _ensure_bucket_exists(self, client):
        """Ensure the bucket exists"""
        try:
            client.head_bucket(Bucket=self.config.bucket_name)
            logger.info(f"Bucket '{self.config.bucket_name}' exists")
        except ClientError as e:
            if e.response["Error"]["Code"] == "404":
                logger.info(f"Creating bucket '{self.config.bucket_name}'")
                client.create_bucket(Bucket=self.config.bucket_name)

    async def shutdown(self):
        """Shutdown storage client"""
        # Note: boto3 clients don't need explicit shutdown
        logger.info("Storage infrastructure shutdown complete")

    async def health_check(self) -> Dict[str, Any]:
        """Check storage infrastructure health"""
        try:
            client = infrastructure_registry.get("storage_client")
            config = infrastructure_registry.get("storage_config")

            if not client or not config:
                return {"healthy": False, "message": "Storage not initialized"}

            # Check connectivity
            client.list_buckets()

            return {
                "healthy": True,
                "message": "Storage infrastructure is healthy",
                "provider": config.get("provider"),
                "bucket": config.get("bucket_name"),
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"Storage health check failed: {str(e)}",
                "error": str(e),
            }
