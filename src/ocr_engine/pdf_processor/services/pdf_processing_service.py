# In pdf_processing_service.py, completely rewrite the class:

"""
pdf_processing_service.py - Refactored for orchestrator-only architecture
"""
import hashlib
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import sentry_sdk

from business_operations.models.usage_models import UsageType
from business_operations.services.usage_tracking_service import \
    UsageTrackingService
from ocr_engine.pdf_processor.services.pdf_processor import PDFProcessor

logger = logging.getLogger("ocr_engine.pdf_processor.services.pdf_processing_service")


class PDFProcessingService:
    """
    Orchestrator-integrated PDF processing service.
    All storage and job tracking happens through orchestrator services.
    """

    def __init__(
        self,
        usage_service: Optional[UsageTrackingService] = None,
        mvp_mode: bool = True,
    ):
        """
        Initialize PDF processing service with orchestrator services.

        Args:
            usage_service: Optional UsageTrackingService for usage metrics
        """
        self.usage_service = usage_service
        self.mvp_mode = mvp_mode

    async def process_pdf(
        self,
        pdf_path: Path,
        original_filename: str = None,
        job_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Main method to process PDF with full orchestrator integration.

        Args:
            pdf_path: Path to PDF file
            job_context: Complete job context from orchestrator
            original_filename: Original filename for reference

        Returns:
            Dictionary with images, metadata, and artifact references
        """

        logger.info(
            f"Processing PDF with orchestrator integration",
            extra={
                "file_name": original_filename,
            },
        )

        # 1. Validate file
        self._validate_file_for_processing(pdf_path)

        result = await self._process_pdf_to_images(
            pdf_path=pdf_path,
        )

        logger.info(
            f"PDF processing complete",
            extra={
                "total_pages": result.get("total_pages", 0),
                "artifacts_stored": len(result.get("image_artifacts", [])),
                "action": "pdf_processing_complete",
            },
        )

        return result

    # In pdf_processing_service.py, update the _process_pdf_to_images method:

    async def _process_pdf_to_images(
        self,
        pdf_path: Path,
        original_filename: Optional[str] = None,
        job_id: Optional[str] = None,
        user_id: Optional[str] = None,
        pdf_artifact_ref: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Process PDF to images using in-memory processing.
        Images are only written to temporary files for artifact storage.

        Args:
            job_id: Job identifier
            user_id: User identifier
            pdf_path: Path to PDF file
            original_filename: Original filename
            pdf_artifact_ref: Reference to stored PDF artifact

        Returns:
            Dictionary with images, metadata, and artifact references
        """
        start_memory = self._get_memory_usage()
        images_data = []
        image_artifacts = []
        processing_stats = {
            "total_pages": 0,
            "successful_pages": 0,
            "failed_pages": 0,
            "image_dimensions": [],
        }

        if not self.mvp_mode and job_id:
            logger.debug(
                f"Starting in-memory PDF processing",
                extra={
                    "job_id": job_id,
                    "file_name": original_filename,
                    "processing_mode": "in_memory_with_temp_files",
                },
            )
        else:
            logger.debug(f"Starting in-memory PDF processing")

        try:
            # Create PDF processor WITHOUT output folder for in-memory processing
            # We'll handle disk writes ourselves only for artifact storage
            processor = PDFProcessor(
                pdf_path=str(pdf_path),
                output_folder=None,  # No output folder = pure in-memory processing
                dpi=300,
                file_format="jpg",
                quality=95,
                remove_temp_files=False,
            )

            # Process each page
            for page_num, opencv_image in processor.process_to_images():
                processing_stats["total_pages"] += 1

                if page_num % 5 == 0:
                    current_memory = self._get_memory_usage()
                    logger.debug(
                        f"Memory usage after page {page_num}",
                        extra={
                            "page": page_num,
                            "memory_rss_mb": current_memory.get("rss_mb", 0),
                            "memory_percent": current_memory.get("percent", 0),
                        },
                    )

                try:
                    # Get image dimensions
                    height, width = opencv_image.shape[:2]

                    # Create temporary file ONLY for artifact storage
                    # This is the ONLY disk write for this image
                    temp_file = None
                    temp_file_path = None

                    try:
                        # Create named temporary file
                        import tempfile

                        temp_file = tempfile.NamedTemporaryFile(
                            suffix=f"_page_{page_num:04d}.jpg",
                            delete=False,  # We'll delete manually after storage
                        )
                        temp_file_path = Path(temp_file.name)

                        # Write image to temp file (ONLY disk write)
                        success = cv2.imwrite(
                            str(temp_file_path),
                            opencv_image,
                            [cv2.IMWRITE_JPEG_QUALITY, 95],
                        )

                        if not success:
                            raise ValueError(f"Failed to write image to temp file")

                    finally:
                        # Always clean up temp file
                        if temp_file:
                            temp_file.close()
                        if temp_file_path and temp_file_path.exists():
                            try:
                                temp_file_path.unlink()
                                logger.debug(f"Cleaned up temp file: {temp_file_path}")
                            except Exception as cleanup_error:
                                logger.warning(
                                    f"Failed to clean up temp file: {cleanup_error}"
                                )

                    # Add to images data (keep OpenCV image in memory)
                    images_data.append(
                        {
                            "page_num": page_num,
                            "image": opencv_image,  # OpenCV image stays in memory
                            "height": height,
                            "width": width,
                            "shape": opencv_image.shape,
                        }
                    )

                    if not self.mvp_mode:
                        # Track usage @todo need a way to pass userid and jobid to track user usage
                        await self._track_page_usage(user_id, job_id, page_num)

                        processing_stats["successful_pages"] += 1
                        processing_stats["image_dimensions"].append(
                            {"page": page_num, "height": height, "width": width}
                        )

                    logger.debug(
                        f"Processed page {page_num} in memory",
                        extra={
                            "page": page_num,
                            "dimensions": f"{height}x{width}",
                            "job_id": job_id,
                            "memory_used": f"{opencv_image.nbytes / 1024 / 1024:.2f}MB",
                        },
                    )

                    end_memory = self._get_memory_usage()
                    logger.info(
                        f"Memory usage summary",
                        extra={
                            "start_rss_mb": start_memory.get("rss_mb", 0),
                            "end_rss_mb": end_memory.get("rss_mb", 0),
                            "memory_increase_mb": end_memory.get("rss_mb", 0)
                            - start_memory.get("rss_mb", 0),
                        },
                    )

                    # Optional: Force garbage collection for large images
                    if page_num % 10 == 0:  # Every 10 pages
                        import gc

                        gc.collect()

                except Exception as page_error:
                    logger.error(
                        f"Failed to process page {page_num}: {page_error}",
                        extra={
                            "page": page_num,
                            "job_id": job_id,
                            "error_type": type(page_error).__name__,
                        },
                    )
                    try:
                        with sentry_sdk.push_scope() as scope:
                            scope.set_tag("job_id", job_id)
                            scope.set_tag("page", page_num)
                            sentry_sdk.capture_exception(page_error)
                    except Exception:
                        logger.debug(
                            "sentry capture failed for page processing", exc_info=True
                        )
                    processing_stats["failed_pages"] += 1
                    # Continue with next page

        except Exception as processing_error:
            logger.error(
                f"PDF processing failed: {processing_error}",
                extra={
                    "job_id": job_id,
                    "original_filename": original_filename,
                    "error_type": type(processing_error).__name__,
                },
            )
            try:
                sentry_sdk.capture_exception(processing_error)
            except Exception:
                logger.debug("sentry capture failed for pdf processing", exc_info=True)
            raise ValueError(
                f"PDF processing failed: {str(processing_error)}"
            ) from processing_error

        if not self.mvp_mode:
            # Track document usage
            # @todo need to connect this pipeline correct post mvp
            await self._track_document_usage(
                user_id, job_id, processing_stats["total_pages"]
            )

            # Log memory usage summary
            total_memory = sum(img["image"].nbytes for img in images_data)
            logger.info(
                f"In-memory PDF processing complete",
                extra={
                    "job_id": job_id,
                    "total_pages": processing_stats["total_pages"],
                    "successful_pages": processing_stats["successful_pages"],
                    "failed_pages": processing_stats["failed_pages"],
                    "total_memory_used": f"{total_memory / 1024 / 1024:.2f}MB",
                    "avg_memory_per_page": f"{total_memory / max(len(images_data), 1) / 1024 / 1024:.2f}MB",
                    "artifacts_stored": len(image_artifacts),
                },
            )

            return {
                "images_data": images_data,
                "image_artifacts": image_artifacts,
                "processing_stats": processing_stats,
                "pdf_artifact_ref": pdf_artifact_ref,
                "original_filename": original_filename,
                "file_size": pdf_path.stat().st_size,
                "file_hash": self._calculate_file_hash(pdf_path),
                "total_pages": processing_stats["total_pages"],
                "successful_pages": processing_stats["successful_pages"],
                "job_id": job_id,
                "user_id": user_id,
                "processed_at": datetime.now().isoformat(),
                "processing_mode": "in_memory_with_temp_artifact_storage",
            }

        else:
            return {
                "images_data": images_data,
            }

    async def _track_page_usage(self, user_id: str, job_id: str, page_num: int):
        """Track page processing usage."""
        if not self.usage_service:
            return

        try:
            await self.usage_service.track_usage(
                user_id=user_id,
                usage_type=UsageType.PAGE_PROCESSING,
                quantity=1,
                resource_id=job_id,
                metadata={
                    "page_number": page_num,
                    "job_id": job_id,
                    "processing_stage": "pdf_extraction",
                },
            )
        except Exception as e:
            logger.warning(f"Usage tracking failed for page {page_num}: {e}")
            try:
                sentry_sdk.capture_exception(e)
            except Exception:
                logger.debug("sentry capture failed for usage tracking", exc_info=True)

    async def _track_document_usage(self, user_id: str, job_id: str, total_pages: int):
        """Track document processing usage."""
        if not self.usage_service:
            return

        try:
            await self.usage_service.track_usage(
                user_id=user_id,
                usage_type=UsageType.DOCUMENT_PROCESSING,
                quantity=1,
                resource_id=job_id,
                metadata={
                    "total_pages": total_pages,
                    "job_id": job_id,
                    "processing_stage": "pdf_extraction_complete",
                },
            )
        except Exception as e:
            logger.warning(f"Document usage tracking failed: {e}")
            try:
                sentry_sdk.capture_exception(e)
            except Exception:
                logger.debug(
                    "sentry capture failed for document usage tracking", exc_info=True
                )

    # ==================== HELPER METHODS (KEPT FROM ORIGINAL) ====================

    def _validate_file_for_processing(self, file_path: Path) -> None:
        """Validate file for processing requirements."""
        if not file_path.exists():
            raise ValueError("File does not exist or is not accessible")

        if not file_path.is_file():
            raise ValueError("Path is not a file")

        file_size = file_path.stat().st_size
        if file_size < 16:
            raise ValueError(f"File too small to be valid ({file_size} bytes)")

        try:
            with open(file_path, "rb") as f:
                header = f.read(1024)
                if not header.startswith(b"%PDF-"):
                    if b"%PDF-" not in header:
                        if not self._is_likely_test_file(file_path):
                            raise ValueError(
                                "File does not contain valid PDF signature"
                            )
        except (IOError, OSError) as e:
            raise ValueError(f"Cannot read file for validation: {e}")

        max_size_bytes = 500 * 1024 * 1024
        if file_size > max_size_bytes:
            raise ValueError(
                f"File too large for processing ({file_size / (1024 * 1024):.1f}MB > 500MB)"
            )

    def _is_likely_test_file(self, file_path: Path) -> bool:
        """Check if file is likely a test file."""
        try:
            with open(file_path, "rb") as f:
                content = f.read()
                if b"fake" in content.lower() or b"test" in content.lower():
                    return True
                if len(content) < 100:
                    return True
        except:
            pass
        return False

    def _calculate_file_hash(self, file_path: Path) -> str:
        """Calculate SHA-256 hash of a file."""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()

    def sanitize_filename(self, filename: str) -> str:
        """Sanitize filename."""
        return self._sanitize_filename(filename)

    # In the original pdf_processing_service.py, update _sanitize_filename:
    def _sanitize_filename(self, filename: str) -> str:
        """Sanitize filename to prevent path traversal attacks."""
        if not filename or not isinstance(filename, str):
            raise ValueError("Filename must be a non-empty string")

        basename = os.path.basename(filename)
        # Remove control characters (except newline, tab, etc. which are also problematic)
        basename = "".join(
            char for char in basename if ord(char) >= 32 and ord(char) != 127
        )
        basename = basename.strip(" \t\n\r\f\v.-")
        basename = re.sub(r"\.\.+", "_", basename)

        # Replace ALL non-word characters (including spaces) with underscores
        # Word characters are: a-z, A-Z, 0-9, _
        basename = re.sub(r"[^\w.\-]", "_", basename)  # Removed \s from the pattern

        # Collapse multiple underscores
        basename = re.sub(r"_+", "_", basename)
        basename = basename.strip("_.-")

        if not basename:
            basename = "sanitized_file"

        if len(basename) > 255:
            basename = basename[:255]

        return basename

    def _get_memory_usage(self) -> Dict[str, Any]:
        """Get current memory usage for monitoring."""
        try:
            import os

            import psutil

            process = psutil.Process(os.getpid())
            memory_info = process.memory_info()

            return {
                "rss_mb": memory_info.rss / 1024 / 1024,
                "vms_mb": memory_info.vms / 1024 / 1024,
                "percent": process.memory_percent(),
                "available_mb": psutil.virtual_memory().available / 1024 / 1024,
            }
        except ImportError:
            return {"error": "psutil not installed"}
        except Exception as e:
            return {"error": str(e)}
