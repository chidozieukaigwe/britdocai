import logging
from typing import Optional

from fastapi import HTTPException, status

from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.ocr.ocr_engine import TesseractOCREngine
from ocr_engine.pdf_processor.services.pdf_processing_service import (
    PDFProcessingService,
)
from ocr_engine.utils.virus_scanner import FileVirusScanner
from orchestrator.pipeline_orchestrator import PipelineOrchestrator
from services.cache import CacheService
from services.database import DatabaseService
from services.storage import StorageService

logger = logging.getLogger("config.dependencies")

# Module-level cache for expensive-to-create service singletons
_database_service_singleton: Optional[DatabaseService] = None


# Dependency for infrastructure health
def get_infrastructure_health():
    """Check if infrastructure is ready"""
    if not infrastructure_registry.is_initialized():
        raise HTTPException(
            status_code=503,
            detail="Infrastructure not initialized. Service unavailable.",
        )


# Dependency factories for business services
def get_database_service() -> DatabaseService:
    """Return a cached DatabaseService instance (Motor async-only) or create one.

    This keeps a single DatabaseService object in the process which holds
    references to Motor collections. Creating multiple DatabaseService instances
    can lead to subtle differences in how tests or background tasks resolve
    the database object; caching reduces that risk for the short-term fix.
    """
    global _database_service_singleton
    try:
        if not infrastructure_registry.is_initialized():
            raise RuntimeError("Infrastructure not initialized. Run bootstrap first.")

        if _database_service_singleton is None:
            # Create and cache the singleton
            _database_service_singleton = DatabaseService()

        return _database_service_singleton
    except (RuntimeError, KeyError, Exception) as e:
        # Log the actual error for debugging
        logger.error(f"DatabaseService creation failed: {e}", exc_info=True)

        raise HTTPException(
            status_code=503, detail="Database service temporarily unavailable"
        )


async def get_cache_service() -> CacheService:
    """Create CacheService instance - business logic only"""
    try:
        if not infrastructure_registry.is_initialized():
            raise RuntimeError("Infrastructure not initialized. Run bootstrap first.")

        return CacheService()

    except RuntimeError as e:
        logger.error(f"CacheService creation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cache service temporarily unavailable",
        )


def get_storage_service() -> StorageService:
    """Create StorageService instance - business logic only"""
    try:
        if not infrastructure_registry.is_initialized():
            raise RuntimeError("Infrastructure not initialized. Run bootstrap first.")
        return StorageService()
    except RuntimeError as e:
        logger.error(f"StorageService creation failed: {e}")
        raise HTTPException(
            status_code=503, detail="Storage service temporarily unavailable"
        )


def get_ocr_engine():
    return TesseractOCREngine()


def get_pdf_processing_service() -> PDFProcessingService:
    return PDFProcessingService()


async def get_pipeline_orchestrator() -> PipelineOrchestrator:
    """
    Dependency injection for Pipeline Orchestrator.
    Creates and returns a configured orchestrator instance.
    """
    try:
        # Create orchestrator
        orchestrator = PipelineOrchestrator()

        return orchestrator

    except Exception as e:
        logger.error(f"Failed to create PipelineOrchestrator: {e}")
        raise


def get_file_virus_scanner() -> FileVirusScanner:
    try:
        virus_scanner = FileVirusScanner()
        return virus_scanner
    except Exception as e:
        logger.error(f"Failed to create VirusScanner: {e}")
        raise
