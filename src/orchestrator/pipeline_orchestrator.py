"""
MVP Pipeline Orchestrator - connects everything together simply.
"""
import asyncio
import json
import logging
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Union

import pandas as pd
import sentry_sdk

from business_operations.models.usage_models import UsageType
from business_operations.services.usage_tracking_service import UsageTrackingService
from orchestrator.dependency_factory import get_pipeline_dep_factory
from orchestrator.job_manager import JobManager
from orchestrator.pdf_extractor import PDFExtractor

logger = logging.getLogger("mvp.pipeline")


class PipelineOrchestrator:
    """
    Minimal pipeline that connects PDF→text→UK processing.
    """

    def __init__(self):
        """
        Initialize with direct dependencies.

        Args:
            config: Simple config dict with:
                - mongo_collection: For job tracking
                - ocr_cleaner: Existing UKVATInvoiceCleaner
                - uk_invoice_service: Existing UKInvoiceProcessingService
        """
        pipeline_jobs_collection = (
            get_pipeline_dep_factory().get_pipeline_orchestrator_mongo_collection()
        )

        # Ensure collection is properly initialized
        if pipeline_jobs_collection is None:
            logger.warning("No MongoDB collection available for job tracking")

        self.job_manager = JobManager(mongo_collection=pipeline_jobs_collection)

        # Simple PDF extractor (reuses existing OCR cleaner)
        ocr_cleaner = get_pipeline_dep_factory().get_ocr_cleaner()

        if ocr_cleaner is None:
            logger.error("OCR cleaner not available")
            raise RuntimeError("OCR cleaner not available")

        self.pdf_extractor = PDFExtractor(ocr_cleaner=ocr_cleaner)

        # Full UK Invoice Processing System (keep as-is - 100% MVP value)
        self.uk_invoice_service = (
            get_pipeline_dep_factory().get_uk_invoice_processing_service()
        )

        if self.uk_invoice_service is None:
            logger.warning("UK invoice service not available")

        logger.info("MVP Pipeline initialized")

    async def process_invoice(
        self,
        pdf_file_path: Optional[Union[str, Path]],
        user_id: str,
        original_filename: str = None,
        uk_invoice_service: Optional[object] = None,
        page_count: Optional[int] = None,
    ) -> str:
        """
        Process invoice - returns job ID immediately.
        """
        try:
            # NOTE: quota reservation is the responsibility of the API layer.
            # The orchestrator no longer performs an early defensive reservation.

            # 1. Create job
            job_id = await self.job_manager.create_job(user_id, original_filename)

            # 2. Start background processing
            asyncio.create_task(
                self._process_background(
                    job_id=job_id,
                    pdf_file_path=pdf_file_path,
                    user_id=user_id,
                    original_filename=original_filename,
                    uk_invoice_service=uk_invoice_service,
                    page_count=page_count,
                )
            )

            logger.info(f"Started processing: {job_id}")
            return job_id

        except Exception as e:
            logger.error(f"Failed to start pipeline: {e}")
            try:
                sentry_sdk.capture_exception(e)
            except Exception:
                logger.debug("sentry capture failed in process_invoice", exc_info=True)
            raise

    async def _process_background(
        self,
        job_id: str,
        pdf_file_path: str,
        user_id: str,
        original_filename: str,
        uk_invoice_service: Optional[object] = None,
        page_count: Optional[int] = None,
    ):
        """
        Background processing pipeline.
        """
        # Track resources to clean up
        import time

        start_time = time.time()
        job_images_dir = None

        try:
            await self.job_manager.update_status(
                job_id, "processing", current_step="validating_file"
            )
            logger.info(f"Processing job {job_id}")

            # ========== STEP 1: VALIDATE FILE EXISTS ==========
            pdf_path = Path(pdf_file_path)

            if not pdf_path.exists():
                error_msg = f"File not found at {pdf_file_path}"
                logger.error(error_msg)
                await self.job_manager.update_status(job_id, "failed", error=error_msg)
                return

            if not pdf_path.is_file():
                error_msg = f"Path is not a file: {pdf_file_path}"
                logger.error(error_msg)
                await self.job_manager.update_status(job_id, "failed", error=error_msg)
                return

            # Create job-specific directory for images (next to the PDF)
            job_images_dir = pdf_path.parent / f"images_{job_id}"
            job_images_dir.mkdir(exist_ok=True)
            logger.debug(f"Created images directory for job {job_id}: {job_images_dir}")

            # ========== STEP 2: PDF → TEXT ==========
            logger.debug(f"Step 1: PDF extraction for {job_id}")
            await self.job_manager.update_status(
                job_id, "processing", current_step="extracting_pdf"
            )

            try:
                # Extract OCR dataframes with job-specific output directory
                ocr_dataframes = await self.pdf_extractor.extract_text_from_pdf(
                    pdf_path, output_dir=job_images_dir
                )

                if not ocr_dataframes:
                    error_msg = "No text extracted from PDF"
                    logger.error(f"{error_msg} for job {job_id}")
                    await self.job_manager.update_status(
                        job_id, "failed", error=error_msg
                    )
                    return

                logger.info(f"Extracted {len(ocr_dataframes)} pages from PDF")

            except Exception as e:
                error_msg = f"PDF extraction failed: {str(e)}"
                logger.error(f"{error_msg} for job {job_id}", exc_info=True)
                await self.job_manager.update_status(job_id, "failed", error=error_msg)
                try:
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("job_id", job_id)
                        sentry_sdk.capture_exception(e)
                except Exception:
                    logger.debug(
                        "sentry capture failed for pdf extraction", exc_info=True
                    )
                return

            # ========== STEP 3: UK INVOICE PROCESSING ==========
            logger.debug(f"Step 2: UK invoice processing for {job_id}")
            await self.job_manager.update_status(
                job_id, "processing", current_step="processing_invoice"
            )

            # Create simple job context (include page_count if provided by caller)
            job_context = {
                "job_id": job_id,
                "user_id": user_id,
                "filename": original_filename,
            }
            if page_count is not None:
                job_context["page_count"] = int(page_count)

            # Call UK Invoice Processing Service with minimal data
            try:
                uk_service = uk_invoice_service or self.uk_invoice_service
                uk_result = await uk_service.process_uk_invoice(
                    ocr_dataframes=ocr_dataframes,  # The actual data it needs
                    zone_results=[],  # Empty - UK system will use pattern extraction
                    bio_results=[],  # Empty - UK system will use pattern extraction
                    job_context=job_context,
                    original_pdf_path=pdf_path,
                )

                metadata = uk_result.get("metadata")

                if metadata["processing"]["status"] != "success":
                    error_msg = uk_result.get("error", "UK processing failed")
                    raise ValueError(error_msg)

                processing_time_ms = int((time.time() - start_time) * 1000)

                # Store result with proper structure
                final_result = {
                    "status": "complete",
                    "result": uk_result,
                    "job_id": job_id,
                    "filename": original_filename,
                    "processing_time_ms": processing_time_ms,  # Add timing
                }

                # ========== STEP 4: STORE RESULT ==========
                logger.info(
                    f"Storing result for job {job_id}: {json.dumps(final_result)[:200]}..."
                )

                await self.job_manager.update_status(
                    job_id, "processing", current_step="storing_results"
                )

                await self.job_manager.update_status(
                    job_id=job_id, status="complete", result=final_result
                )

                logger.info(f"Job {job_id} completed successfully")

                # Record usage. Reservation must have been performed by the API
                # (or other upstream caller). If usage tracking fails, log and continue.
                try:
                    usage_svc = UsageTrackingService()
                    await usage_svc.track_usage(
                        user_id,
                        UsageType.DOCUMENT_PROCESSING,
                        1,
                        resource_id=job_id,
                        metadata={"filename": original_filename},
                    )
                    logger.info(f"Recorded usage for job {job_id} (user {user_id})")
                except Exception as e:
                    logger.warning(f"Failed to record usage for job {job_id}: {e}")

            except Exception as e:
                # Catch any errors from UK invoice processing and mark the job as failed
                error_msg = f"UK invoice processing failed: {e}"
                logger.error(error_msg, exc_info=True)
                await self.job_manager.update_status(job_id, "failed", error=error_msg)
                try:
                    with sentry_sdk.push_scope() as scope:
                        scope.set_tag("job_id", job_id)
                        sentry_sdk.capture_exception(e)
                except Exception:
                    logger.debug(
                        "sentry capture failed for uk processing", exc_info=True
                    )
                return

        except Exception as e:
            error_msg = f"Processing failed for job {job_id}: {str(e)}"
            logger.error(error_msg, exc_info=True)
            try:
                with sentry_sdk.push_scope() as scope:
                    scope.set_tag("job_id", job_id if "job_id" in locals() else None)
                    sentry_sdk.capture_exception(e)
            except Exception:
                logger.debug(
                    "sentry capture failed for background processing", exc_info=True
                )
            await self.job_manager.update_status(job_id, "failed", error=error_msg)

        finally:
            # Record pipeline total duration metric (best-effort)
            try:
                import time as _time

                duration = _time.time() - start_time
                try:
                    from ocr_engine.metrics.observability_core import (
                        pipeline_job_duration_seconds,
                    )

                    try:
                        pipeline_job_duration_seconds.labels(stage="total").observe(
                            duration
                        )
                    except Exception:
                        logger.debug(
                            "Failed to observe pipeline_job_duration_seconds",
                            exc_info=True,
                        )
                except Exception:
                    pass
            except Exception:
                pass

            # ========== STEP 5: CLEANUP ==========
            # Always cleanup job images directory
            if job_images_dir and job_images_dir.exists():
                try:
                    shutil.rmtree(job_images_dir, ignore_errors=True)
                    logger.debug(
                        f"Cleaned up images directory for job {job_id}: {job_images_dir}"
                    )
                except Exception as e:
                    logger.warning(
                        f"Failed to cleanup images directory {job_images_dir} for job {job_id}: {e}"
                    )

    async def get_job_status(self, job_id: str) -> Optional[dict[str, Any]]:
        """Get job status."""
        job = await self.job_manager.get_job(job_id)

        if not job:
            return None

        # Remove MongoDB ID for clean response
        job.pop("_id", None)
        return job

    # In pipeline_orchestrator.py - Update get_job_result()
    async def get_job_result(
        self, job_id: str
    ) -> Union[Optional[dict[str, Union[Optional[str], Any]]], Any]:
        """Get job result if complete."""
        logger.info(f"Getting result for job {job_id}")

        job = await self.job_manager.get_job(job_id)

        if not job:
            logger.warning(f"Job {job_id} not found")
            return None

        logger.info(
            f"Job {job_id} status: {job.get('status')}, has_result: {'result' in job}"
        )

        if job.get("status") != "complete":
            status_msg = job.get("status")
            logger.info(f"Job {job_id} not complete: {status_msg}")
            return {
                "status": status_msg,
                "message": "Job still processing"
                if status_msg == "processing"
                else "Job failed",
                "error": job.get("error"),
            }

        result = job.get("result", {})
        logger.info(f"Job {job_id} result type: {type(result)}, empty: {not result}")

        return result

    @staticmethod
    async def cleanup_job_file(file_path: Path, job_id: str):
        """Clean up job-specific file after processing"""
        try:
            if file_path and file_path.exists():
                # Wait a bit to ensure processing is done (safety delay)
                await asyncio.sleep(2)

                # Try multiple times in case file is still in use
                for attempt in range(5):
                    try:
                        file_path.unlink(missing_ok=True)
                        logger.info(
                            f"Job file cleaned up: {file_path} for job {job_id}"
                        )
                        break
                    except Exception as e:
                        if attempt < 4:
                            logger.warning(
                                f"Retrying file cleanup for {job_id} (attempt {attempt + 1}): {e}"
                            )
                            await asyncio.sleep(1)
                        else:
                            logger.error(
                                f"Failed to cleanup job file {file_path} for job {job_id}: {e}"
                            )
        except Exception as e:
            logger.error(f"Error in job file cleanup for {job_id}: {e}")
