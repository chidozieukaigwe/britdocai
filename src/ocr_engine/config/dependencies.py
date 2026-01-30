import logging
from fastapi import Depends, HTTPException, status

from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.ocr.ocr_engine import TesseractOCREngine
from orchestrator.pipeline_orchestrator import PipelineOrchestrator

from services.database import DatabaseService
from services.cache import CacheService
from services.storage import StorageService

from ocr_engine.utils.virus_scanner import FileVirusScanner
from ocr_engine.pdf_processor.services.pdf_processing_service import PDFProcessingService


logger = logging.getLogger("config.dependencies")

# Dependency for infrastructure health
def get_infrastructure_health():
    """Check if infrastructure is ready"""
    if not infrastructure_registry.is_initialized():
        raise HTTPException(
            status_code=503,
            detail="Infrastructure not initialized. Service unavailable."
        )

# Dependency factories for business services
def get_database_service() -> DatabaseService:
    """Create DatabaseService instance - business logic only"""
    try:
        if not infrastructure_registry.is_initialized():
            raise RuntimeError("Infrastructure not initialized. Run bootstrap first.")

        return DatabaseService()
    except (RuntimeError, KeyError) as e:
        # Log the actual error for debugging
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"DatabaseService creation failed: {e}")

        raise HTTPException(
            status_code=503,
            detail="Database service temporarily unavailable"
        )
    except NotImplementedError as e:
        # This is the specific error from PyMongo
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"PyMongo compatibility error: {e}")

        raise HTTPException(
            status_code=503,
            detail="Database service configuration error"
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
            detail="Cache service temporarily unavailable"
        )

def get_storage_service() -> StorageService:
    """Create StorageService instance - business logic only"""
    try:
        if not infrastructure_registry.is_initialized():
            raise RuntimeError("Infrastructure not initialized. Run bootstrap first.")
        return StorageService()
    except RuntimeError as e:
        logger.error(f"StorageService creation failed: {e}")
        raise HTTPException(status_code=503, detail="Storage service temporarily unavailable")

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

