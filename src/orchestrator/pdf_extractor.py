"""
Reuse the good parts of PDF/OCR processors - simplified for MVP.
"""
import asyncio
import logging
import tempfile
from pathlib import Path
from typing import List, Dict, Any

import cv2
import pandas as pd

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

    async def extract_text_from_pdf(self, pdf_path: Path) -> List[pd.DataFrame]:
        """
        Extract text from PDF using existing OCR cleaner.

        Returns:
            List of DataFrames (one per page) with text columns
        """
        logger.info(f"Extracting text from PDF: {pdf_path}")

        # 1. Convert PDF to images (reusing existing logic)
        images = await self._pdf_to_images(pdf_path)

        # 2. OCR each image using existing cleaner
        ocr_dataframes = []

        for i, image_path in enumerate(images):
            try:
                # Use existing OCR cleaner
                result = self.ocr_cleaner.process_document(
                    image_path=image_path,
                )

                if result['status'] == 'success':
                    df = result['data']
                    if not df.empty:
                        # Add minimal metadata
                        df['page_number'] = i + 1
                        ocr_dataframes.append(df)
                        logger.debug(f"Page {i + 1}: {len(df)} text elements")
                    else:
                        logger.warning(f"No text on page {i + 1}")
                else:
                    logger.warning(f"OCR failed for page {i + 1}: {result.get('error')}")

            except Exception as e:
                logger.error(f"Error processing page {i + 1}: {e}")
                # Continue with other pages

        logger.info(f"PDF extraction complete: {len(ocr_dataframes)} pages")
        return ocr_dataframes

    async def _pdf_to_images(self, pdf_path: Path) -> List[str]:
        """
        Convert PDF to images - simplified version of existing logic.
        """
        images = []

        try:
            # Try to use existing PDF service if available
            from src.ocr_engine.pdf_processor.services.pdf_processor import PDFProcessor
            from src.ocr_engine.pdf_processor.services.pdf_processing_service import PDFProcessingService

            pdf_service = PDFProcessingService(mvp_mode=True)

            pdf_service_process_result = await pdf_service.process_pdf(pdf_path=pdf_path)

            # Extract images from result - need to save them for downstream processing
            images_data = pdf_service_process_result.get('images_data', [])

            # Save images to temporary directory for OCR processing
            with tempfile.TemporaryDirectory() as tmp_images_dir:
                tmp_images_path = Path(tmp_images_dir)

                for img_data in images_data:
                    page_num = img_data['page_num']
                    cv_image = img_data['image']

                    # Save image to temp directory for OCR
                    image_path = tmp_images_path / f"page_{page_num:04d}.jpg"
                    cv2.imwrite(str(image_path), cv_image)
                    images.append(str(image_path))

                    logger.debug(f"Saved in-memory image to temp file for OCR", extra={
                        "page": page_num,
                        "temp_path": str(image_path)
                    })
        except ImportError:
            logger.warning("PDFProcessor not available, using fallback")
            # Simple fallback - for MVP, we could even skip image conversion
            # and use direct PDF text extraction if needed

        return images

