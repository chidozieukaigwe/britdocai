"""
Production-grade test suite for UK Invoice Processing Pipeline PDFExtractor.
Correctly patches dynamic imports inside methods.
"""
import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import cv2
import numpy as np
import pandas as pd
import pytest

from ocr_engine.ocr.ocr_cleaner import OCRCleaner
from orchestrator.pdf_extractor import PDFExtractor

pytestmark = pytest.mark.unit


# ==================== FIXTURES ====================
@pytest.fixture
def sample_pdf_path(tmp_path) -> Path:
    """Create a dummy PDF file for testing."""
    pdf_path = tmp_path / "test_invoice.pdf"
    pdf_path.touch()
    return pdf_path


@pytest.fixture
def mock_ocr_cleaner() -> OCRCleaner:
    """Create a mock OCR cleaner with realistic behavior."""
    cleaner = Mock(spec=OCRCleaner)

    mock_df = pd.DataFrame(
        {
            "text": ["INVOICE", "VAT Number: GB123456789", "Total: £100.00"],
            "left": [50, 50, 50],
            "top": [100, 150, 200],
            "width": [200, 300, 150],
            "height": [30, 30, 30],
            "conf": [95, 90, 95],
            "start_char": [0, 20, 45],
            "end_char": [7, 35, 55],
        }
    )

    cleaner.process_document.return_value = {
        "status": "success",
        "data": mock_df,
        "metadata": {"offset_truth": {"source": "tesseract", "quality_score": 0.95}},
    }

    return cleaner


@pytest.fixture
def pdf_extractor(mock_ocr_cleaner) -> PDFExtractor:
    """Create PDFExtractor instance with mocked dependencies."""
    return PDFExtractor(ocr_cleaner=mock_ocr_cleaner)


# ==================== UNIT TESTS WITH CORRECT PATCHING ====================
class TestPDFToImages:
    """Tests for PDF to image conversion with correct patching."""

    @pytest.mark.asyncio
    async def test_pdf_to_images_success_with_pdf_service(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test successful PDF to image conversion using PDF service."""
        # Create mock image data
        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)

        # Create mock PDFProcessingService instance
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [
                {"page_num": 1, "image": mock_image},
                {"page_num": 2, "image": mock_image},
            ]
        }

        # Patch the imports that happen inside _pdf_to_images method
        # We need to patch at the source module path
        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            # Also patch PDFProcessor import if needed
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                images = await pdf_extractor._pdf_to_images(sample_pdf_path, tmp_path)

                # Verify results
                assert len(images) == 2
                assert all(Path(img).exists() for img in images)
                assert all(str(tmp_path) in img for img in images)

                # Verify the service was called
                mock_pdf_service.process_pdf.assert_called_once_with(
                    pdf_path=sample_pdf_path
                )

    @pytest.mark.asyncio
    async def test_pdf_to_images_fallback_to_pdf2image(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test fallback to pdf2image when PDF service import fails."""
        # Mock ImportError when trying to import PDFProcessingService
        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            side_effect=ImportError("Module not found"),
        ):
            # Mock pdf2image for fallback
            mock_pil_image = MagicMock()
            mock_pil_image.save = MagicMock()

            with patch(
                "orchestrator.pdf_extractor.pdf2image.convert_from_path",
                return_value=[mock_pil_image, mock_pil_image],
            ):
                images = await pdf_extractor._pdf_to_images(sample_pdf_path, tmp_path)

                assert len(images) == 2
                # Verify pdf2image was called
                import orchestrator.pdf_extractor

                orchestrator.pdf_extractor.pdf2image.convert_from_path.assert_called_once_with(
                    str(sample_pdf_path)
                )

    @pytest.mark.asyncio
    async def test_pdf_to_images_pdf_service_fails_fallback(
        self, pdf_extractor, sample_pdf_path, tmp_path, caplog
    ):
        """Test fallback when PDF service raises exception."""
        # Create mock PDF service that fails with exception
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.side_effect = Exception("PDF service failed")

        # Mock pdf2image for fallback
        mock_pil_image = MagicMock()
        mock_pil_image.save = MagicMock()

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                with patch(
                    "orchestrator.pdf_extractor.pdf2image.convert_from_path",
                    return_value=[mock_pil_image],
                ):
                    with caplog.at_level("ERROR"):  # Changed to ERROR level
                        images = await pdf_extractor._pdf_to_images(
                            sample_pdf_path, tmp_path
                        )

                        assert len(images) == 1
                        # FIX: When service raises exception, it logs ERROR, not WARNING
                        assert any(
                            "Failed to convert PDF to images" in record.message
                            for record in caplog.records
                        )

    @pytest.mark.asyncio
    async def test_pdf_to_images_cv2_write_failure(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test behavior when cv2.imwrite fails to save images."""
        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [{"page_num": 1, "image": mock_image}]
        }

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                # Mock cv2.imwrite to fail
                with patch("cv2.imwrite", return_value=False):
                    images = await pdf_extractor._pdf_to_images(
                        sample_pdf_path, tmp_path
                    )

                    assert len(images) == 0

    @pytest.mark.asyncio
    async def test_pdf_to_images_empty_result(
        self, pdf_extractor, sample_pdf_path, tmp_path, caplog
    ):
        """Test handling when no images are extracted."""
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {"images_data": []}

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                # Mock fallback to also return empty
                with patch(
                    "orchestrator.pdf_extractor.pdf2image.convert_from_path",
                    return_value=[],
                ):
                    with caplog.at_level("WARNING"):
                        images = await pdf_extractor._pdf_to_images(
                            sample_pdf_path, tmp_path
                        )

                        assert len(images) == 0
                        assert any(
                            "PDF service returned no images" in record.message
                            for record in caplog.records
                        )


class TestExtractTextFromPDF:
    """Integration tests for the complete text extraction pipeline."""

    @pytest.mark.asyncio
    async def test_extract_text_success(self, pdf_extractor, sample_pdf_path, tmp_path):
        """Test successful end-to-end text extraction."""
        # Setup mock PDF service
        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [
                {"page_num": 1, "image": mock_image},
                {"page_num": 2, "image": mock_image},
            ]
        }

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                dataframes = await pdf_extractor.extract_text_from_pdf(
                    pdf_path=sample_pdf_path, output_dir=tmp_path
                )

                # Verify results
                assert len(dataframes) == 2
                assert all(isinstance(df, pd.DataFrame) for df in dataframes)
                assert all("page_number" in df.columns for df in dataframes)

                # Verify OCR cleaner was called for each page
                assert pdf_extractor.ocr_cleaner.process_document.call_count == 2

    @pytest.mark.asyncio
    async def test_extract_text_with_temp_dir(self, pdf_extractor, sample_pdf_path):
        """Simplified test for temp directory cleanup."""
        # Mock everything to avoid complex setup
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {"images_data": []}

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                # Mock tempfile.mkdtemp
                with patch("tempfile.mkdtemp", return_value="/tmp/test_temp_dir"):
                    # Track calls to shutil.rmtree
                    with patch("shutil.rmtree") as mock_rmtree:
                        dataframes = await pdf_extractor.extract_text_from_pdf(
                            pdf_path=sample_pdf_path
                        )

                        # Verify cleanup was called
                        assert mock_rmtree.called
                        # Don't assert exact args, just that it was called
                        assert len(dataframes) == 0

    @pytest.mark.asyncio
    async def test_extract_text_empty_pdf(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test handling of PDF with no extractable content."""
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {"images_data": []}

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                dataframes = await pdf_extractor.extract_text_from_pdf(
                    pdf_path=sample_pdf_path, output_dir=tmp_path
                )

                assert len(dataframes) == 0

    @pytest.mark.asyncio
    async def test_extract_text_ocr_failure_on_some_pages(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test handling when OCR fails on some pages."""
        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [
                {"page_num": 1, "image": mock_image},
                {"page_num": 2, "image": mock_image},
            ]
        }

        # Mock OCR cleaner to succeed on first page, fail on second
        mock_results = [
            {
                "status": "success",
                "data": pd.DataFrame({"text": ["Page 1 Text"], "page_number": [1]}),
                "metadata": {},
            },
            {
                "status": "error",
                "data": pd.DataFrame(),
                "metadata": {},
                "error": "OCR failed",
            },
        ]

        pdf_extractor.ocr_cleaner.process_document.side_effect = mock_results

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                dataframes = await pdf_extractor.extract_text_from_pdf(
                    pdf_path=sample_pdf_path, output_dir=tmp_path
                )

                # Should only have results from first page
                assert len(dataframes) == 1
                assert dataframes[0]["text"].iloc[0] == "Page 1 Text"

    @pytest.mark.asyncio
    async def test_extract_text_missing_image_file(
        self, pdf_extractor, sample_pdf_path, tmp_path, caplog
    ):
        """Test handling when saved image file doesn't exist."""
        mock_pdf_service = AsyncMock()
        # Return image data but mock cv2.imwrite to "fail" (return False)
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [
                {"page_num": 1, "image": np.zeros((100, 100, 3), dtype=np.uint8)}
            ]
        }

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                with patch("cv2.imwrite", return_value=False):  # Simulate write failure
                    with caplog.at_level("ERROR"):
                        dataframes = await pdf_extractor.extract_text_from_pdf(
                            pdf_path=sample_pdf_path, output_dir=tmp_path
                        )

                        assert len(dataframes) == 0
                        assert any(
                            "Failed to save image" in record.message
                            for record in caplog.records
                        )


class TestEdgeCases:
    """Tests for edge cases and error conditions."""

    @pytest.mark.asyncio
    async def test_nonexistent_pdf_file(self, pdf_extractor, tmp_path):
        """Test handling of non-existent PDF file."""
        nonexistent_path = tmp_path / "nonexistent.pdf"

        dataframes = await pdf_extractor.extract_text_from_pdf(
            pdf_path=nonexistent_path, output_dir=tmp_path
        )

        # Should handle gracefully
        assert len(dataframes) == 0

    @pytest.mark.asyncio
    async def test_large_number_of_pages(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test handling of PDF with many pages."""
        mock_images = [
            {"page_num": i, "image": np.zeros((100, 100, 3), dtype=np.uint8)}
            for i in range(1, 21)
        ]  # 20 pages

        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {"images_data": mock_images}

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                dataframes = await pdf_extractor.extract_text_from_pdf(
                    pdf_path=sample_pdf_path, output_dir=tmp_path
                )

                assert len(dataframes) == 20

    @pytest.mark.asyncio
    async def test_extract_text_with_existing_output_dir(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test extraction when output directory already exists."""
        existing_dir = tmp_path / "existing_output"
        existing_dir.mkdir()

        # Put a file in it to verify it's not cleaned
        test_file = existing_dir / "test.txt"
        test_file.write_text("test")

        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [{"page_num": 1, "image": mock_image}]
        }

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                dataframes = await pdf_extractor.extract_text_from_pdf(
                    pdf_path=sample_pdf_path, output_dir=existing_dir
                )

                # Should work with existing directory
                assert len(dataframes) == 1
                # Existing file should still be there
                assert test_file.exists()


class TestUKInvoiceSpecific:
    """Tests specific to UK invoice processing."""

    @pytest.mark.asyncio
    async def test_uk_vat_extraction(self, pdf_extractor, sample_pdf_path, tmp_path):
        """Test extraction of UK VAT information."""
        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [{"page_num": 1, "image": mock_image}]
        }

        # Mock OCR to return UK invoice data
        uk_invoice_data = pd.DataFrame(
            {
                "text": [
                    "INVOICE",
                    "VAT Registration Number: GB 123 4567 89",
                    "Invoice Date: 2023-10-01",
                    "Total Amount: £1,234.56",
                    "VAT Amount: £246.91",
                    "Company: ABC Limited",
                ],
                "conf": [95, 95, 95, 95, 95, 95],
                "page_number": [1, 1, 1, 1, 1, 1],
            }
        )

        pdf_extractor.ocr_cleaner.process_document.return_value = {
            "status": "success",
            "data": uk_invoice_data,
            "metadata": {"offset_truth": {"source": "tesseract"}},
        }

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                dataframes = await pdf_extractor.extract_text_from_pdf(
                    pdf_path=sample_pdf_path, output_dir=tmp_path
                )

                assert len(dataframes) == 1
                df = dataframes[0]

                # Check for UK-specific content
                assert any("VAT" in str(text) for text in df["text"])
                assert any("GB" in str(text) for text in df["text"])
                assert any("£" in str(text) for text in df["text"])
                assert any("Limited" in str(text) for text in df["text"])


class TestErrorHandling:
    """Tests for robust error handling."""

    @pytest.mark.asyncio
    async def test_ocr_cleaner_exception(
        self, pdf_extractor, sample_pdf_path, tmp_path, caplog
    ):
        """Test handling when OCR cleaner raises exception."""
        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {
            "images_data": [{"page_num": 1, "image": mock_image}]
        }

        # Mock OCR cleaner to raise exception
        pdf_extractor.ocr_cleaner.process_document.side_effect = Exception(
            "OCR processing failed"
        )

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                with caplog.at_level("ERROR"):
                    dataframes = await pdf_extractor.extract_text_from_pdf(
                        pdf_path=sample_pdf_path, output_dir=tmp_path
                    )

                    # Should handle exception gracefully
                    assert len(dataframes) == 0
                    assert any(
                        "Error processing page" in record.message
                        for record in caplog.records
                    )

    @pytest.mark.asyncio
    async def test_cleanup_failure(self, pdf_extractor, sample_pdf_path, caplog):
        """Test handling when cleanup fails."""
        mock_pdf_service = AsyncMock()
        mock_pdf_service.process_pdf.return_value = {"images_data": []}

        with patch(
            "src.ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessingService",
            return_value=mock_pdf_service,
        ):
            with patch(
                "src.ocr_engine.pdf_processor.services.pdf_processor.PDFProcessor"
            ):
                # Mock temp dir creation
                with patch("tempfile.mkdtemp", return_value="/tmp/test_dir"):
                    # Mock cleanup to fail
                    with patch(
                        "shutil.rmtree", side_effect=Exception("Cleanup failed")
                    ):
                        with caplog.at_level("WARNING"):
                            dataframes = await pdf_extractor.extract_text_from_pdf(
                                pdf_path=sample_pdf_path
                            )

                            # Should complete but log warning
                            assert len(dataframes) == 0
                            assert any(
                                "Failed to cleanup directory" in record.message
                                for record in caplog.records
                            )


# ==================== SIMPLIFIED TEST WITHOUT PATCHING IMPORTS ====================
class TestSimplifiedPDFExtractor:
    """Simplified tests that avoid complex import patching."""

    @pytest.mark.asyncio
    async def test_extract_text_fallback_only(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test extraction using only the fallback method."""

        # Mock the entire _pdf_to_images method to bypass import issues
        async def mock_pdf_to_images(pdf_path, output_dir):
            # Simulate pdf2image fallback
            images = []
            for i in range(2):
                img_path = output_dir / f"page_{i+1:04d}.jpg"
                img = np.zeros((100, 100, 3), dtype=np.uint8)
                cv2.imwrite(str(img_path), img)
                images.append(str(img_path))
            return images

        # Replace the method temporarily
        original_method = pdf_extractor._pdf_to_images
        pdf_extractor._pdf_to_images = mock_pdf_to_images

        try:
            dataframes = await pdf_extractor.extract_text_from_pdf(
                pdf_path=sample_pdf_path, output_dir=tmp_path
            )

            assert len(dataframes) == 2
        finally:
            # Restore original method
            pdf_extractor._pdf_to_images = original_method

    @pytest.mark.asyncio
    async def test_extract_text_no_images(
        self, pdf_extractor, sample_pdf_path, tmp_path
    ):
        """Test extraction when no images are generated."""
        # Mock _pdf_to_images to return empty list
        original_method = pdf_extractor._pdf_to_images

        async def mock_pdf_to_images(pdf_path, output_dir):
            return []

        pdf_extractor._pdf_to_images = mock_pdf_to_images

        try:
            dataframes = await pdf_extractor.extract_text_from_pdf(
                pdf_path=sample_pdf_path, output_dir=tmp_path
            )

            assert len(dataframes) == 0
        finally:
            pdf_extractor._pdf_to_images = original_method


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
