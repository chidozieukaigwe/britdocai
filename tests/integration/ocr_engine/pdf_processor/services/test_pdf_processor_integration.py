import pytest
import os
import cv2
import numpy as np

pytestmark = pytest.mark.integration

from ocr_engine.pdf_processor.services.pdf_processor import PDFProcessor


class TestPDFProcessorIntegration:
    """Integration tests for PDFProcessor"""

    @pytest.fixture
    def real_pdf_sample(self, tmp_path):
        try:
            from reportlab.pdfgen import canvas
            from reportlab.lib.pagesizes import letter

            pdf_path = tmp_path / "sample.pdf"
            c = canvas.Canvas(str(pdf_path), pagesize=letter)
            c.drawString(100, 750, "Test PDF Document")
            c.drawString(100, 730, "Page 1")
            c.showPage()
            c.drawString(100, 750, "Test PDF Document")
            c.drawString(100, 730, "Page 2")
            c.showPage()
            c.save()
            return str(pdf_path)
        except ImportError:
            pytest.skip("ReportLab not installed for PDF generation")

    def test_integration_with_generated_pdf(self, real_pdf_sample, tmp_path):
        temp_output_dir = str(tmp_path / "out")
        os.makedirs(temp_output_dir, exist_ok=True)

        processor = PDFProcessor(
            pdf_path=real_pdf_sample,
            output_folder=temp_output_dir,
            dpi=150,
            file_format="jpg",
            quality=85
        )

        results = list(processor.process_to_images())
        assert len(results) == 2
        for page_num, image in results:
            assert image is not None
            assert isinstance(image, np.ndarray)
            expected_path = os.path.join(temp_output_dir, f"page_{page_num:04d}.jpg")
            assert os.path.exists(expected_path)
            loaded_image = cv2.imread(expected_path)
            assert loaded_image is not None

    @pytest.mark.asyncio
    async def test_full_async_pipeline_integration(self, real_pdf_sample, tmp_path):
        temp_output_dir = str(tmp_path / "out")
        os.makedirs(temp_output_dir, exist_ok=True)

        processor = PDFProcessor(
            pdf_path=real_pdf_sample,
            output_folder=temp_output_dir,
            dpi=150
        )

        # Use a minimal cache mock
        from unittest.mock import AsyncMock
        mock_cache = AsyncMock()
        mock_cache.get_cached_images.return_value = None
        mock_cache.cache_images.return_value = None
        processor.cache_manager = mock_cache

        result = await processor.execute_processing_pipeline()
        assert len(result) == 2
        assert all(path.endswith('.jpg') for path in result)
        assert all(os.path.exists(path) for path in result)


