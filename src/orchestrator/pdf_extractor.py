"""
Reuse the good parts of PDF/OCR processors - simplified for MVP.
"""
import asyncio
import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import pandas as pd
import pdf2image

from ocr_engine.ocr.ocr_cleaner import OCRCleaner

logger = logging.getLogger("mvp.pdf_extractor")


class PDFExtractor:
    """
    Simplified PDF→text extraction reusing existing OCR cleaner.
    """

    def __init__(self, ocr_cleaner: OCRCleaner):
        """
        Initialize with existing OCR cleaner.

        Args:
            ocr_cleaner: Existing UKVATInvoiceCleaner instance
        """
        self.ocr_cleaner = ocr_cleaner
        logger.info("SimplePDFExtractor initialized")

    async def extract_text_from_pdf(
        self, pdf_path: Path, output_dir: Optional[Path] = None
    ) -> List[pd.DataFrame]:
        """
        Extract text from PDF using existing OCR cleaner.

        Args:
            pdf_path: Path to PDF file
            output_dir: Directory to save temporary images. If None, creates temp dir.

        Returns:
            List of DataFrames (one per page) with text columns
        """
        logger.info(f"Extracting text from PDF: {pdf_path}")

        # Create output directory if not provided
        should_cleanup = False
        if output_dir is None:
            output_dir = Path(tempfile.mkdtemp(prefix="pdf_extract_"))
            should_cleanup = True
            logger.debug(f"Created temporary output directory: {output_dir}")
        else:
            output_dir.mkdir(exist_ok=True, parents=True)
            logger.debug(f"Using provided output directory: {output_dir}")

        try:
            # 1. Convert PDF to images (reusing existing logic)
            images = await self._pdf_to_images(pdf_path, output_dir)

            if not images:
                logger.warning(f"No images extracted from PDF: {pdf_path}")
                return []

            logger.debug(f"Converted PDF to {len(images)} images in {output_dir}")

            # 2. OCR each image using existing cleaner
            ocr_dataframes = []

            for i, image_path in enumerate(images):
                try:
                    image_path_obj = Path(image_path)

                    # Verify image exists before processing
                    if not image_path_obj.exists():
                        logger.error(f"Image file not found: {image_path}")
                        continue

                    if not image_path_obj.is_file():
                        logger.error(f"Image path is not a file: {image_path}")
                        continue

                    # Use existing OCR cleaner
                    result = self.ocr_cleaner.process_document(
                        image_path=image_path,
                    )

                    if result["status"] == "success":
                        df = result["data"]
                        if not df.empty:
                            # Add minimal metadata
                            df["page_number"] = i + 1
                            ocr_dataframes.append(df)
                            logger.debug(f"Page {i + 1}: {len(df)} text elements")
                        else:
                            logger.warning(f"No text on page {i + 1}")
                    else:
                        logger.warning(
                            f"OCR failed for page {i + 1}: {result.get('error')}"
                        )

                except Exception as e:
                    logger.error(f"Error processing page {i + 1}: {e}", exc_info=True)
                    # Continue with other pages

            logger.info(
                f"PDF extraction complete: {len(ocr_dataframes)} pages from {len(images)} images"
            )
            return ocr_dataframes

        except Exception as e:
            logger.error(f"PDF extraction failed: {e}", exc_info=True)
            return []

        finally:
            # Clean up output directory only if we created it
            if should_cleanup:
                try:
                    shutil.rmtree(output_dir, ignore_errors=True)
                    logger.debug(f"Cleaned up temporary directory: {output_dir}")
                except Exception as e:
                    logger.warning(f"Failed to cleanup directory {output_dir}: {e}")

    async def _pdf_to_images(self, pdf_path: Path, output_dir: Path) -> List[str]:
        """
        Convert PDF to images and save to output directory.

        Args:
            pdf_path: Path to PDF file
            output_dir: Directory to save images

        Returns:
            List of image file paths
        """
        images = []

        try:
            # Try to use existing PDF service if available
            from src.ocr_engine.pdf_processor.services.pdf_processing_service import \
                PDFProcessingService
            from src.ocr_engine.pdf_processor.services.pdf_processor import \
                PDFProcessor

            pdf_service = PDFProcessingService(mvp_mode=True)
            pdf_service_process_result = await pdf_service.process_pdf(
                pdf_path=pdf_path
            )

            # Extract images from result - need to save them for downstream processing
            images_data = pdf_service_process_result.get("images_data", [])

            logger.debug(f"PDF service extracted {len(images_data)} images")

            for img_data in images_data:
                page_num = img_data["page_num"]
                cv_image = img_data["image"]

                # Save image to output directory for OCR
                image_path = output_dir / f"page_{page_num:04d}.jpg"
                success = cv2.imwrite(str(image_path), cv_image)

                if success:
                    images.append(str(image_path))
                    logger.debug(f"Saved image for page {page_num}: {image_path}")
                else:
                    logger.error(f"Failed to save image for page {page_num}")

            # If no images from PDF service, try fallback
            if not images:
                logger.warning("PDF service returned no images, trying fallback...")
                images = await self._pdf_to_images_fallback(pdf_path, output_dir)

        except ImportError as e:
            logger.warning(f"PDFProcessor not available, using fallback: {e}")
            images = await self._pdf_to_images_fallback(pdf_path, output_dir)

        except Exception as e:
            logger.error(f"Failed to convert PDF to images: {e}", exc_info=True)
            # Try fallback
            images = await self._pdf_to_images_fallback(pdf_path, output_dir)

        return images

    async def _pdf_to_images_fallback(
        self, pdf_path: Path, output_dir: Path
    ) -> List[str]:
        """
        Fallback PDF to image conversion using pdf2image.

        Args:
            pdf_path: Path to PDF file
            output_dir: Directory to save images

        Returns:
            List of image file paths
        """
        images = []

        try:
            import pdf2image

            logger.debug(f"Converting PDF to images using pdf2image: {pdf_path}")

            # Convert PDF to PIL images
            pil_images = pdf2image.convert_from_path(str(pdf_path))

            logger.debug(f"pdf2image converted {len(pil_images)} pages")

            for i, pil_image in enumerate(pil_images):
                # Save each page as JPEG
                image_path = output_dir / f"page_{i+1:04d}.jpg"
                pil_image.save(str(image_path), "JPEG", quality=95)
                images.append(str(image_path))

                logger.debug(f"Saved fallback image for page {i+1}: {image_path}")

        except ImportError as e:
            logger.error(f"pdf2image not available: {e}")
        except Exception as e:
            logger.error(f"pdf2image conversion failed: {e}", exc_info=True)

        return images
