# tests/test_pdf_processor.py
import asyncio
import os
import shutil
import tempfile
from pathlib import Path
from typing import Generator, List, Tuple
from unittest.mock import AsyncMock, MagicMock, Mock, create_autospec, patch

import cv2
import numpy as np
import pytest

from ocr_engine.pdf_processor.services.pdf_converter import PDFConverter
from ocr_engine.pdf_processor.services.pdf_processor import PDFProcessor

pytestmark = pytest.mark.unit


# ============================================================================
# Shared Fixtures (available at module level)
# ============================================================================


@pytest.fixture
def sample_pdf_path() -> str:
    """Create a dummy PDF file for testing"""
    temp_dir = tempfile.mkdtemp()
    pdf_path = os.path.join(temp_dir, "test_document.pdf")

    # Create a minimal PDF-like file
    with open(pdf_path, "wb") as f:
        f.write(b"%PDF-1.4\n%fake PDF for testing")

    yield pdf_path

    # Cleanup
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)


@pytest.fixture
def temp_output_dir() -> str:
    """Create temporary output directory"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir

    # Cleanup
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)


@pytest.fixture
def mock_cv_image():
    """Create a mock OpenCV image"""
    return np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)


@pytest.fixture
def mock_pil_image():
    """Create a mock PIL image"""
    from PIL import Image

    return Image.new("RGB", (100, 100), color="red")


@pytest.fixture
def mock_cache_manager():
    """Create a mock cache manager"""
    mock = AsyncMock()
    mock.get_cached_images = AsyncMock()
    mock.cache_images = AsyncMock()
    return mock


@pytest.fixture
def mock_pdf_converter():
    """Create a mock PDF converter"""
    mock = Mock(spec=PDFConverter)
    mock.convert_to_images = Mock()
    mock.cleanup_temp_files = Mock()
    return mock


# ============================================================================
# Test Classes
# ============================================================================


class TestPDFProcessor:
    """Test suite for PDFProcessor service"""

    # ...existing unit tests...


# Integration tests were moved to tests/integration/ocr_engine/pdf_processor/services/test_pdf_processor_integration.py
# This module now contains only unit tests (marked with pytestmark = pytest.mark.unit)


# ============================================================================
# Parameterized Tests (at module level to use module-level fixtures)
# ============================================================================


@pytest.mark.parametrize(
    "file_format,quality",
    [
        ("jpg", 50),
        ("jpg", 95),
        ("png", 50),
        ("png", 95),
    ],
)
def test_different_formats_and_qualities(
    file_format,
    quality,
    sample_pdf_path,
    temp_output_dir,
    mock_cv_image,
    mock_pil_image,
    mock_pdf_converter,
):
    """Parameterized test for different formats and qualities"""
    # Mock the PDFConverter in the processor
    with patch(
        "ocr_engine.pdf_processor.services.pdf_processor.PDFConverter"
    ) as mock_converter_class:
        mock_converter_class.return_value = mock_pdf_converter
        mock_pdf_converter.convert_to_images.return_value = [
            (1, mock_cv_image, mock_pil_image)
        ]

        processor = PDFProcessor(
            pdf_path=sample_pdf_path,
            output_folder=temp_output_dir,
            file_format=file_format,
            quality=quality,
        )

        # Mock cv2.imwrite
        with patch("cv2.imwrite") as mock_imwrite:
            mock_imwrite.return_value = True

            # Process should complete without error
            results = list(processor.process_to_images())
            assert len(results) == 1

            # Verify file was saved with correct extension
            if processor.converted_image_paths:
                saved_path = processor.converted_image_paths[0]
                expected_ext = "png" if file_format == "png" else "jpg"
                assert saved_path.endswith(f".{expected_ext}")


# ============================================================================
# Additional Comprehensive Tests
# ============================================================================


class TestPDFProcessorComprehensive:
    """Comprehensive tests for edge cases and error conditions"""

    @pytest.mark.asyncio
    async def test_execute_processing_with_actual_exception(
        self, sample_pdf_path, temp_output_dir, mock_cache_manager, mock_pdf_converter
    ):
        """Test that exceptions in process_to_images are propagated"""
        with patch(
            "ocr_engine.pdf_processor.services.pdf_processor.PDFConverter"
        ) as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path, output_folder=temp_output_dir
            )

            # Replace cache manager
            processor.cache_manager = mock_cache_manager
            mock_cache_manager.get_cached_images.return_value = None

            # Mock convert_to_images to raise a specific exception
            mock_pdf_converter.convert_to_images.side_effect = ValueError(
                "PDF conversion error"
            )

            # Should raise the exception
            with pytest.raises(ValueError, match="PDF conversion error"):
                await processor.execute_processing_pipeline()

            # Cache should not be updated on error
            mock_cache_manager.cache_images.assert_not_awaited()

    def test_process_to_images_no_images(
        self, sample_pdf_path, temp_output_dir, mock_pdf_converter
    ):
        """Test processing when PDF has no pages"""
        with patch(
            "ocr_engine.pdf_processor.services.pdf_processor.PDFConverter"
        ) as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path, output_folder=temp_output_dir
            )

            # Empty generator
            mock_pdf_converter.convert_to_images.return_value = []

            results = list(processor.process_to_images())
            assert len(results) == 0
            assert processor.pagesCount == 0
            assert processor.converted_image_paths == []

    def test_process_to_images_cv2_imwrite_failure(
        self,
        sample_pdf_path,
        temp_output_dir,
        mock_pdf_converter,
        mock_cv_image,
        mock_pil_image,
    ):
        """Test handling of cv2.imwrite failure"""
        with patch(
            "ocr_engine.pdf_processor.services.pdf_processor.PDFConverter"
        ) as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path, output_folder=temp_output_dir
            )

            mock_pdf_converter.convert_to_images.return_value = [
                (1, mock_cv_image, mock_pil_image)
            ]

            # Mock cv2.imwrite to fail
            with patch("cv2.imwrite") as mock_imwrite:
                mock_imwrite.return_value = False  # Indicates failure

                # Should still process without crashing
                results = list(processor.process_to_images())
                assert len(results) == 1
                # The path might still be added even if imwrite failed
                # This depends on the implementation
