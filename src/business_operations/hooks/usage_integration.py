import logging
from business_operations.services.usage_tracking_service import UsageTrackingService
from business_operations.models.usage_models import UsageType

logger = logging.getLogger("business.operations.integration")


async def track_document_processing_usage(job_id: str, user_id: str, page_count: int):
    """Track usage for document processing jobs"""
    try:
        usage_service = UsageTrackingService()

        # Track document processing
        await usage_service.track_usage(
            user_id=user_id,
            usage_type=UsageType.DOCUMENT_PROCESSING,
            quantity=1,  # One document
            resource_id=job_id,
            metadata={"page_count": page_count}
        )

        # Track page processing (main cost driver)
        await usage_service.track_usage(
            user_id=user_id,
            usage_type=UsageType.PAGE_PROCESSING,
            quantity=page_count,
            resource_id=job_id
        )

        logger.info(f"Document processing usage tracked", extra={
            "user_id": user_id,
            "job_id": job_id,
            "page_count": page_count,
            "action": "document_usage_tracked"
        })

    except Exception as e:
        logger.error(f"Failed to track document processing usage: {e}", extra={
            "user_id": user_id,
            "job_id": job_id,
            "action": "document_usage_tracking_error",
            "error": str(e)
        })