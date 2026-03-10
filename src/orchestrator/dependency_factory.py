# ===== FILE: orchestrator/dependency_factory.py =====
"""
Simple, reliable dependency factory for Pipeline Architecture.
No magic, no complex patterns - just straightforward initialization.
"""
import logging
from datetime import datetime
from typing import Any, Dict, Optional

import sentry_sdk

from business_operations.services.usage_tracking_service import UsageTrackingService

logger = logging.getLogger("orchestrator.dependency_factory")


class PipelineDependencyFactory:
    """
    Factory for creating pipeline dependencies in correct order.
    Designed to be used ONLY by the pipeline architecture layer.
    """

    def __init__(self):
        """
        Initialize factory with configuration.
        """

        self._initialized_services: Dict[str, Any] = {}
        self._initialization_errors: Dict[str, str] = {}

        logger.info(f"PipelineDependencyFactory initialized")

    # ==================== CORE SERVICE FACTORIES ====================

    def get_storage_service(self):
        """Get or create StorageService"""
        if "storage_service" not in self._initialized_services:
            try:
                from services.storage import StorageService

                self._initialized_services["storage_service"] = StorageService()
                logger.info("StorageService initialized")
            except ImportError as e:
                logger.error(f"Failed to import StorageService: {e}")
                try:
                    sentry_sdk.capture_exception(e)
                except Exception:
                    logger.debug(
                        "sentry capture failed in get_storage_service", exc_info=True
                    )
                self._initialization_errors["storage_service"] = str(e)
                # For MVP, we can continue without storage service
                self._initialized_services["storage_service"] = None

        return self._initialized_services["storage_service"]

    def get_database_service(self):
        """Get or create DatabaseService"""
        if "database_service" not in self._initialized_services:
            try:
                from services.database import DatabaseService

                db_service = DatabaseService()
                self._initialized_services["database_service"] = db_service

                # Store mongo collection references
                if hasattr(db_service, "database"):
                    # Store pipeline collection
                    if hasattr(db_service.database, "pipeline_orchestration_jobs"):
                        self._initialized_services[
                            "pipeline_orchestrator_mongo_collection"
                        ] = db_service.database.pipeline_orchestration_jobs

                    # Store other collections if they exist
                    collection_mapping = {
                        "job_management": "job_management",
                        "review_manager": "review_manager",
                        "document_registry": "document_registry",
                        "training_data_batches": "training_data_batches",
                        "pipeline_orchestration_job_artifacts": "pipeline_orchestration_job_artifacts",
                    }

                    for attr_name, collection_name in collection_mapping.items():
                        if hasattr(db_service.database, collection_name):
                            self._initialized_services[
                                f"{attr_name}_collection"
                            ] = getattr(db_service.database, collection_name)

                logger.info("DatabaseService initialized")
            except ImportError as e:
                logger.error(f"Failed to import DatabaseService: {e}")
                try:
                    sentry_sdk.capture_exception(e)
                except Exception:
                    logger.debug(
                        "sentry capture failed in get_database_service", exc_info=True
                    )
                self._initialization_errors["database_service"] = str(e)
                # Create fallback
                self._initialized_services["database_service"] = None

        return self._initialized_services["database_service"]

    def get_pipeline_orchestrator_mongo_collection(self):
        """Get pipeline orchestrator MongoDB collection"""
        if "pipeline_orchestrator_mongo_collection" not in self._initialized_services:
            db_service = self.get_database_service()
            # FIX: Compare with None explicitly
            if db_service is not None and hasattr(db_service, "database"):
                if hasattr(db_service.database, "pipeline_orchestration_jobs"):
                    self._initialized_services[
                        "pipeline_orchestrator_mongo_collection"
                    ] = db_service.database.pipeline_orchestration_jobs
                else:
                    self._initialized_services[
                        "pipeline_orchestrator_mongo_collection"
                    ] = None
            else:
                self._initialized_services[
                    "pipeline_orchestrator_mongo_collection"
                ] = None

        return self._initialized_services["pipeline_orchestrator_mongo_collection"]

    def get_pipeline_orchestrator_storage_service(self):
        """Get pipeline orchestrator storage service"""

        if "pipeline_orchestrator_storage_service" not in self._initialized_services:
            try:
                from orchestrator.services.pipeline_orchestrator_storage_service import (
                    PipelineOrchestratorStorageService,
                )

                db_service = self.get_database_service()

                if (
                    "pipeline_orchestrator_mongo_collection"
                    not in self._initialized_services
                ):
                    if db_service is not None and hasattr(db_service, "database"):
                        if hasattr(db_service.database, "pipeline_orchestration_jobs"):
                            self._initialized_services[
                                "pipeline_orchestrator_mongo_collection"
                            ] = db_service.database.pipeline_orchestration_jobs

                if (
                    "pipeline_orchestrator_job_artifacts_collection"
                    not in self._initialized_services
                ):
                    if db_service is not None and hasattr(db_service, "database"):
                        if hasattr(
                            db_service.database, "pipeline_orchestration_job_artifacts"
                        ):
                            self._initialized_services[
                                "pipeline_orchestrator_job_artifacts_collection"
                            ] = db_service.database.pipeline_orchestration_job_artifacts

                pipeline_orchestrator_mongo_collection = self._initialized_services[
                    "pipeline_orchestrator_mongo_collection"
                ]
                pipeline_orchestrator_job_artifacts_collection = (
                    self._initialized_services[
                        "pipeline_orchestrator_job_artifacts_collection"
                    ]
                )

                storage_service = self.get_storage_service()

                s3_client = (
                    getattr(storage_service, "client", None)
                    if storage_service
                    else None
                )

                original_docs_bucket = "original_docs_bucket"
                docs_data_bucket = "docs_data_bucket"
                docs_data_results_bucket = "docs_data_results_bucket"
                pipeline_storage_service_config = {}
                try:
                    from ocr_engine.config.factory import get_config

                    config = get_config()
                    pipeline_storage_service_config = {
                        "s3_buckets": {
                            "original_docs_bucket": getattr(
                                config.storage,
                                "original_docs_bucket",
                                original_docs_bucket,
                            ),
                            "docs_data_bucket": getattr(
                                config.storage, "docs_data_bucket", docs_data_bucket
                            ),
                            "docs_data_results_bucket": getattr(
                                config.storage,
                                "docs_data_results_bucket",
                                docs_data_results_bucket,
                            ),
                        }
                    }

                except ImportError:
                    pass

                self._initialized_services[
                    "pipeline_orchestrator_storage_service"
                ] = PipelineOrchestratorStorageService(
                    jobs_collection=pipeline_orchestrator_mongo_collection,
                    artifacts_collection=pipeline_orchestrator_job_artifacts_collection,
                    s3_client=s3_client,
                    config=pipeline_storage_service_config,
                )

                logger.info("Pipeline Orchestrator Storage Service initialized")

            except ImportError as e:
                logger.warning(
                    f"Pipeline Orchestrator Storage Service not available: {e}"
                )
                self._initialized_services[
                    "pipeline_orchestrator_storage_service"
                ] = None

        return self._initialized_services["pipeline_orchestrator_storage_service"]

    def get_ocr_cleaner(self):
        """Get or create UKVATInvoiceCleaner"""
        if "ocr_cleaner" not in self._initialized_services:
            try:
                from src.ocr_engine.ocr import OCRCleaner

                self._initialized_services["ocr_cleaner"] = OCRCleaner()
                logger.info("OCR Cleaner initialized")
            except ImportError as e:
                logger.error(f"Failed to import OCRCleaner: {e}")
                self._initialization_errors["ocr_cleaner"] = str(e)
                raise

        return self._initialized_services["ocr_cleaner"]

    def get_document_registry(self):
        """Get or create DocumentRegistry (optional for MVP)"""
        if "document_registry" not in self._initialized_services:
            try:
                from ocr_engine.document_grouping.document_registry import (
                    DocumentRegistry,
                )

                db_service = self.get_database_service()

                # Get document registry collection
                doc_registry_collection = None
                if hasattr(db_service, "database") and hasattr(
                    db_service.database, "document_registry"
                ):
                    doc_registry_collection = db_service.database.document_registry
                elif hasattr(db_service, "document_registry"):
                    doc_registry_collection = db_service.document_registry

                if doc_registry_collection:
                    self._initialized_services["document_registry"] = DocumentRegistry(
                        doc_registry_collection
                    )
                    logger.info("DocumentRegistry initialized")
                else:
                    logger.warning("No document registry collection available")
                    self._initialized_services["document_registry"] = None
            except ImportError as e:
                logger.warning(f"DocumentRegistry not available: {e}")
                self._initialized_services["document_registry"] = None

        return self._initialized_services["document_registry"]

    def get_uk_invoice_processing_service(self):
        """Get UK Invoice Processing Service."""
        if "uk_invoice_service" not in self._initialized_services:
            try:
                from uk_invoice_processing.services.uk_invoice_processing_service import (
                    UKInvoiceProcessingService,
                )

                # Use centralized feature policy defaults for app-level instance
                try:
                    from business_operations.services.feature_policy import (
                        flags_for_tier,
                    )

                    # Default shared instance should use the 'free' tier by design
                    _default = flags_for_tier("free")
                except Exception:
                    # Fallback to sensible defaults if policy unavailable
                    _default = {
                        "enable_hmrc_validation": True,
                        "enable_mtd_transformation": True,
                        "enable_address_parsing": True,
                    }

                # Create UK invoice processing service with configuration
                self._initialized_services[
                    "uk_invoice_service"
                ] = UKInvoiceProcessingService(
                    enable_hmrc_validation=_default.get("enable_hmrc_validation", True),
                    enable_mtd_transformation=_default.get(
                        "enable_mtd_transformation", True
                    ),
                    enable_address_parsing=_default.get("enable_address_parsing", True),
                    performance_timeout=30,
                    cache_ttl=300,
                )
                logger.info("UKInvoiceProcessingService initialized")
            except ImportError as e:
                logger.warning(f"UKInvoiceProcessingService not available: {e}")
                self._initialization_errors["uk_invoice_service"] = str(e)
                # Don't raise - make it optional
                self._initialized_services["uk_invoice_service"] = None
            except Exception as e:
                logger.error(f"Failed to initialize UKInvoiceProcessingService: {e}")
                self._initialization_errors["uk_invoice_service"] = str(e)
                self._initialized_services["uk_invoice_service"] = None

        return self._initialized_services["uk_invoice_service"]

    def cleanup(self):
        """Clean up any resources"""
        # Clean up services
        for service_name, service in self._initialized_services.items():
            if service and hasattr(service, "close"):
                try:
                    service.close()
                    logger.debug(f"Closed service: {service_name}")
                except Exception as e:
                    logger.warning(f"Failed to close service {service_name}: {e}")
            elif service and hasattr(service, "__aexit__"):
                try:
                    import asyncio

                    asyncio.run(service.__aexit__(None, None, None))
                    logger.debug(f"Async closed service: {service_name}")
                except Exception as e:
                    logger.warning(f"Failed to async close service {service_name}: {e}")

        self._initialized_services.clear()
        logger.info("PipelineDependencyFactory cleaned up")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()


# Singleton configuration instance
_factory: Optional[PipelineDependencyFactory] = None


def get_pipeline_dep_factory() -> PipelineDependencyFactory:
    """Get or create configuration instance"""
    global _factory
    if _factory is None:
        _factory = PipelineDependencyFactory()
    return _factory
