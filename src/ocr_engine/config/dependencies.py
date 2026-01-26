import logging
from fastapi import Depends, HTTPException, status

from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.ocr.ocr_engine import TesseractOCREngine
from ocr_engine.ocr.services.ocr_service import OCRProcessingService
from ocr_engine.pdf_processor.services.pdf_processing_service import PDFProcessingService
from ocr_engine.tagging.registry.tag_config_registry import TagConfigRegistry
from ocr_engine.tagging.services.bio_tagging_service import BIOTaggingService
from ocr_engine.zone_labelling.services.zone_processing_service import ZoneProcessingService
from ocr_engine.zone_labelling.registry.database_zone_registry import DatabaseZoneRegistry
from orchestrator.services.pipeline_orchestrator import PipelineOrchestrator

from services.database import DatabaseService
from services.cache import CacheService
from services.storage import StorageService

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
        return StorageService()
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))


#@todo remove dependency no more required pdf processing api will be removed soon
def get_pdf_processing_service(
        db_service=Depends(get_database_service),
        storage_service=Depends(get_storage_service)
) -> PDFProcessingService:
    """
    Dependency factory that uses StorageService directly.
    """
    try:
        # Create and return the service with StorageService
        return PDFProcessingService(
            storage_service=storage_service,  # Pass StorageService directly
            mongo_collection=db_service.pdf_jobs,
            business_ops_collections={
                "usage_records": db_service.usage_records
            }
        )

    except Exception as e:
        logger.error(f"Failed to create PDFProcessingService: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"PDF processing service unavailable: {str(e)}"
        )

def get_pdf_processing_service_celery() -> PDFProcessingService:
    """
    Get PDF processing service for Celery tasks.
    This can be used if Celery tasks need to call back to the main app.
    """
    # This would use the same initialization as the FastAPI app
    # For now, we'll reuse the existing dependency
    return get_pdf_processing_service()


def get_ocr_engine():
    return TesseractOCREngine()
def get_ocr_processing_service() -> OCRProcessingService:
    storage_strategy = get_storage_service() # Reuse the same storage strategy
    ocr_engine = get_ocr_engine()
    return OCRProcessingService(storage_strategy, ocr_engine)

def get_zone_registry(db_service=Depends(get_database_service)):
    mongo_collection = db_service.zone_configs
    return DatabaseZoneRegistry(mongo_collection)

def get_zone_processing_service() -> ZoneProcessingService:
    zone_registry_collection = get_zone_registry().mongo_collection
    return ZoneProcessingService(mongo_collection=zone_registry_collection, use_mongo=True)


async def get_pipeline_orchestrator() -> PipelineOrchestrator:
    """
    Dependency injection for Pipeline Orchestrator.
    Creates and returns a configured orchestrator instance.
    """
    # @todo this needs to be modified
    try:
        # Get dependent services
        from ocr_engine.config.dependencies import (
            get_pdf_processing_service,
            get_storage_service,
            get_database_service
        )

        pdf_service =  get_pdf_processing_service()
        storage_service =  get_storage_service()
        db_service = get_database_service()

        # Create UKVATInvoiceCleaner
        from src.ocr_engine.ocr.cleaners.uk_vat_invoice_cleaner import UKVATInvoiceCleaner
        ocr_cleaner = UKVATInvoiceCleaner(
            default_lang="en",
            enable_admin_monitoring=True,
            vat_registered_only=True
        )

        # Create ZoneProcessingService
        from src.ocr_engine.zone_labelling.services.zone_processing_service import ZoneProcessingService
        zone_service = ZoneProcessingService(use_mongo=False)

        # Create orchestrator
        orchestrator = PipelineOrchestrator(
            pdf_service=pdf_service,
            ocr_cleaner=ocr_cleaner,
            zone_service=zone_service,
            storage_service=storage_service,
            mongo_collection=db_service.pipeline_orchestration_jobs
        )

        return orchestrator

    except Exception as e:
        logger.error(f"Failed to create PipelineOrchestrator: {e}")
        raise

def get_bio_tagging_service() -> BIOTaggingService:
    db_service = get_database_service()
    collection = db_service.tagging_configs
    config_registry = TagConfigRegistry(collection)
    return BIOTaggingService(config_registry)
