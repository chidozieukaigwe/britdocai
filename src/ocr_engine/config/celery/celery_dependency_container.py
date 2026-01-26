# celery_dependencies.py
import os
import logging
from typing import Optional

import boto3
from botocore.client import Config as AWSConfig
from botocore.exceptions import ClientError

from ocr_engine.config.infrastructure.registry import infrastructure_registry
from services.database import DatabaseService
from services.storage import StorageService
from ocr_engine.pdf_processor.services.pdf_processing_service import PDFProcessingService
from data_encryption.services.document_encryption_service import get_encryption_service

logger = logging.getLogger("celery.dependencies")


class CeleryDependencyContainer:
    """
    Dependency container for Celery workers.
    Handles initialization of all services needed by Celery tasks.
    """
    _instance: Optional['CeleryDependencyContainer'] = None

    def __init__(self):
        self._initialized = False
        self.db_service: Optional[DatabaseService] = None
        self.storage_service: Optional[StorageService] = None
        self.pdf_processing_service: Optional[PDFProcessingService] = None
        self.mongo_collection = None

    @classmethod
    def get_instance(cls) -> 'CeleryDependencyContainer':
        """Singleton pattern - get or create the container instance"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def initialize(self) -> None:
        """Initialize all dependencies - call this before using any services"""
        if self._initialized:
            logger.debug("Dependencies already initialized")
            return

        try:
            logger.info("Initializing Celery dependencies...")

            # Initialize infrastructure components
            self._init_storage_infrastructure()
            self._init_encryption_service()

            # Initialize business services
            self._init_database_service()
            self._init_storage_service()
            self._init_pdf_processing_service()

            self._initialized = True
            logger.info("Celery dependencies initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize Celery dependencies: {e}")
            raise

    def _init_storage_infrastructure(self) -> None:
        """Initialize storage infrastructure (S3 client) for Celery"""
        # Skip if already initialized
        if infrastructure_registry.get("storage_client"):
            logger.debug("Storage infrastructure already initialized")
            return

        logger.info("Initializing storage infrastructure for Celery...")

        # Get configuration from environment variables
        aws_access_key_id = os.environ.get("AWS_ACCESS_KEY_ID")
        aws_secret_access_key = os.environ.get("AWS_SECRET_ACCESS_KEY")
        aws_region = os.environ.get("AWS_REGION", "us-east-1")
        s3_bucket = os.environ.get("S3_BUCKET_NAME")
        storage_endpoint = os.environ.get("STORAGE_ENDPOINT_URL")

        if not s3_bucket:
            raise ValueError("S3_BUCKET_NAME environment variable is required")

        # Create S3 client based on configuration
        if storage_endpoint:
            # Local/minio development
            logger.info(f"Using local S3 storage at {storage_endpoint}")
            s3_client = boto3.client(
                's3',
                endpoint_url=storage_endpoint,
                aws_access_key_id=aws_access_key_id or "minioadmin",
                aws_secret_access_key=aws_secret_access_key or "minioadmin",
                config=AWSConfig(signature_version='s3v4')
            )
            provider = "local"
        elif aws_access_key_id and aws_secret_access_key:
            # AWS production
            logger.info(f"Using AWS S3 in region {aws_region}")
            s3_client = boto3.client(
                's3',
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
                region_name=aws_region,
                config=AWSConfig(signature_version='s3v4')
            )
            provider = "aws"
        else:
            # Try to use AWS credentials from environment/instance profile
            logger.info("Using AWS credentials from environment/instance profile")
            s3_client = boto3.client('s3', config=AWSConfig(signature_version='s3v4'))
            provider = "aws"

        # Verify bucket exists
        try:
            s3_client.head_bucket(Bucket=s3_bucket)
            logger.info(f"Bucket '{s3_bucket}' verified")
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == '404':
                logger.warning(f"Bucket '{s3_bucket}' does not exist, attempting to create...")
                try:
                    if provider == "local":
                        s3_client.create_bucket(Bucket=s3_bucket)
                    else:
                        s3_client.create_bucket(
                            Bucket=s3_bucket,
                            CreateBucketConfiguration={'LocationConstraint': aws_region}
                        )
                    logger.info(f"Bucket '{s3_bucket}' created successfully")
                except Exception as create_error:
                    raise RuntimeError(f"Failed to create bucket '{s3_bucket}': {create_error}")
            else:
                raise RuntimeError(f"Cannot access bucket '{s3_bucket}': {error_code}")

        # Store in infrastructure registry
        infrastructure_registry.register("storage_client", s3_client)
        infrastructure_registry.register("storage_config", {
            "bucket_name": s3_bucket,
            "provider": provider,
            "max_file_size_mb": int(os.environ.get("MAX_FILE_SIZE_MB", "100")),
            "region": aws_region,
            "endpoint_url": storage_endpoint
        })

        logger.info("Storage infrastructure initialized")

    def _init_encryption_service(self) -> None:
        """Initialize encryption service"""
        # This will initialize the global encryption service
        encryption_service = get_encryption_service()
        logger.info("Encryption service initialized")

    def _init_database_service(self) -> None:
        """Initialize database service"""
        try:
            self.db_service = DatabaseService()
            self.mongo_collection = self.db_service.pdf_jobs
            logger.info("Database service initialized")
        except Exception as e:
            logger.error(f"Failed to initialize database service: {e}")
            raise

    def _init_storage_service(self) -> None:
        """Initialize storage service"""
        try:
            self.storage_service = StorageService()
            logger.info("Storage service initialized")
        except Exception as e:
            logger.error(f"Failed to initialize storage service: {e}")
            raise

    def _init_pdf_processing_service(self) -> None:
        """Initialize PDF processing service"""
        try:
            if not self.db_service or not self.storage_service:
                raise RuntimeError("Dependencies not initialized")

            self.pdf_processing_service = PDFProcessingService(
                storage_service=self.storage_service,
                mongo_collection=self.db_service.pdf_jobs,
                business_ops_collections={
                    "usage_records": self.db_service.usage_records
                }
            )
            logger.info("PDF processing service initialized")
        except Exception as e:
            logger.error(f"Failed to initialize PDF processing service: {e}")
            raise

    def get_pdf_processing_service(self) -> PDFProcessingService:
        """Get PDF processing service, initializing if needed"""
        if not self._initialized:
            self.initialize()

        if not self.pdf_processing_service:
            raise RuntimeError("PDF processing service not available")

        return self.pdf_processing_service

    def get_mongo_collection(self):
        """Get MongoDB collection, initializing if needed"""
        if not self._initialized:
            self.initialize()

        if not self.mongo_collection:
            raise RuntimeError("MongoDB collection not available")

        return self.mongo_collection

    def get_storage_service(self) -> StorageService:
        """Get storage service, initializing if needed"""
        if not self._initialized:
            self.initialize()

        if not self.storage_service:
            raise RuntimeError("Storage service not available")

        return self.storage_service

    def health_check(self) -> dict:
        """Check health of all dependencies"""
        try:
            if not self._initialized:
                return {"status": "not_initialized", "healthy": False}

            checks = {
                "database": bool(self.db_service),
                "storage": bool(self.storage_service),
                "pdf_processing": bool(self.pdf_processing_service),
                "mongo_collection": bool(self.mongo_collection),
            }

            all_healthy = all(checks.values())

            return {
                "status": "healthy" if all_healthy else "degraded",
                "healthy": all_healthy,
                "checks": checks,
                "initialized": self._initialized
            }

        except Exception as e:
            return {
                "status": "unhealthy",
                "healthy": False,
                "error": str(e),
                "initialized": self._initialized
            }


# Global helper functions
def get_container() -> CeleryDependencyContainer:
    """Get the Celery dependency container instance"""
    return CeleryDependencyContainer.get_instance()


def get_pdf_processing_service() -> PDFProcessingService:
    """Convenience function to get PDF processing service"""
    container = get_container()
    return container.get_pdf_processing_service()


def get_mongo_collection():
    """Convenience function to get MongoDB collection"""
    container = get_container()
    return container.get_mongo_collection()


def get_storage_service() -> StorageService:
    """Convenience function to get storage service"""
    container = get_container()
    return container.get_storage_service()


def initialize_dependencies() -> None:
    """Initialize all dependencies explicitly"""
    container = get_container()
    container.initialize()