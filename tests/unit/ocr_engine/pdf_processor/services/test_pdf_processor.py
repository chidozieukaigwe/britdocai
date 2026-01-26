# tests/test_pdf_processor.py
import pytest
import asyncio
import tempfile
import shutil
import os
from unittest.mock import Mock, patch, AsyncMock, MagicMock, create_autospec
from pathlib import Path
import cv2
import numpy as np
from typing import Generator, List, Tuple

from ocr_engine.pdf_processor.services.pdf_processor import PDFProcessor
from ocr_engine.pdf_processor.services.pdf_converter import PDFConverter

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
    with open(pdf_path, 'wb') as f:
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
    return Image.new('RGB', (100, 100), color='red')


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

    @pytest.fixture
    def pdf_processor(self, sample_pdf_path, temp_output_dir, mock_pdf_converter) -> PDFProcessor:
        """Create PDFProcessor instance with mocked dependencies"""
        # Create processor
        processor = PDFProcessor(
            pdf_path=sample_pdf_path,
            output_folder=temp_output_dir,
            dpi=150,
            file_format="jpg",
            quality=85,
            remove_temp_files=True
        )

        # Replace the pdf_converter with our mock
        processor.pdf_converter = mock_pdf_converter

        return processor

    @pytest.fixture
    def pdf_processor_no_output(self, sample_pdf_path, mock_pdf_converter) -> PDFProcessor:
        """Create PDFProcessor without output folder"""
        processor = PDFProcessor(
            pdf_path=sample_pdf_path,
            output_folder=None,
            dpi=150,
            file_format="jpg",
            quality=85
        )

        # Replace the pdf_converter with our mock
        processor.pdf_converter = mock_pdf_converter

        return processor

    def test_initialization(self, sample_pdf_path, temp_output_dir):
        """Test PDFProcessor initialization with various configurations"""
        # Test with output folder
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
            mock_converter = Mock()
            mock_converter_class.return_value = mock_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir,
                dpi=300,
                file_format="png",
                quality=90,
                remove_temp_files=False
            )

            assert processor.pdf_path == sample_pdf_path
            assert processor.output_folder == temp_output_dir
            assert processor.dpi == 300
            assert processor.file_format == "png"
            assert processor.quality == 90
            assert processor.remove_temp_files == False
            assert processor.converted_image_paths == []
            assert processor.pagesCount == 0

            # Verify PDFConverter was initialized
            mock_converter_class.assert_called_once()

        # Test without output folder
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
            mock_converter = Mock()
            mock_converter_class.return_value = mock_converter

            processor = PDFProcessor(sample_pdf_path)
            assert processor.output_folder is None

    def test_process_to_images_with_output_folder(
            self,
            pdf_processor,
            mock_pdf_converter,
            mock_cv_image,
            mock_pil_image
    ):
        """Test image processing with output folder"""
        # Setup mock to return one page
        mock_pdf_converter.convert_to_images.return_value = [
            (1, mock_cv_image, mock_pil_image)
        ]

        # Mock cv2.imwrite
        with patch('cv2.imwrite') as mock_imwrite:
            mock_imwrite.return_value = True

            # Execute processing
            results = list(pdf_processor.process_to_images())

            # Verify results
            assert len(results) == 1
            page_num, image = results[0]
            assert page_num == 1
            assert image.shape == mock_cv_image.shape

            # Verify state was updated
            assert pdf_processor.pagesCount == 1
            assert len(pdf_processor.converted_image_paths) == 1

            # Verify converter was called with correct parameters
            mock_pdf_converter.convert_to_images.assert_called_once_with(
                pdf_path=pdf_processor.pdf_path,
                dpi=150,
                output_folder=pdf_processor.output_folder,
                file_format="jpg",
                quality=85
            )

            # Verify imwrite was called
            mock_imwrite.assert_called_once()

    def test_process_to_images_without_output_folder(
            self,
            pdf_processor_no_output,
            mock_pdf_converter,
            mock_cv_image,
            mock_pil_image
    ):
        """Test image processing without saving to disk"""
        # Setup mock
        mock_pdf_converter.convert_to_images.return_value = [
            (1, mock_cv_image, mock_pil_image),
            (2, mock_cv_image, mock_pil_image)
        ]

        # Execute processing
        results = list(pdf_processor_no_output.process_to_images())

        # Verify results
        assert len(results) == 2
        assert pdf_processor_no_output.pagesCount == 2
        assert len(pdf_processor_no_output.converted_image_paths) == 0

        # Verify converter was called
        mock_pdf_converter.convert_to_images.assert_called_once()

    @patch('ocr_engine.pdf_processor.services.pdf_processor.logger')
    def test_process_to_images_with_searchable_pdf_service(
            self,
            mock_logger,
            pdf_processor,
            mock_pdf_converter,
            mock_cv_image,
            mock_pil_image
    ):
        """Test processing with searchable PDF service"""
        # Add searchable_pdf_service attribute
        mock_pdf_service = Mock()
        mock_pdf_service.generate_searchable_pdf = Mock()
        pdf_processor.searchable_pdf_service = mock_pdf_service

        # Setup mock converter
        mock_pdf_converter.convert_to_images.return_value = [(1, mock_cv_image, mock_pil_image)]

        # Mock cv2.imwrite
        with patch('cv2.imwrite') as mock_imwrite:
            mock_imwrite.return_value = True

            # Process
            list(pdf_processor.process_to_images())

            # Verify searchable PDF was called
            mock_pdf_service.generate_searchable_pdf.assert_called_once()

    @pytest.mark.asyncio
    async def test_execute_processing_pipeline_cache_hit(
            self,
            pdf_processor,
            mock_cache_manager
    ):
        """Test pipeline execution with cache hit"""
        # Replace the cache manager with our mock
        pdf_processor.cache_manager = mock_cache_manager

        # Setup cache hit
        cached_paths = ["/cached/image1.jpg", "/cached/image2.jpg"]
        mock_cache_manager.get_cached_images.return_value = cached_paths

        # Execute pipeline
        result = await pdf_processor.execute_processing_pipeline()

        # Verify cache was checked and used
        mock_cache_manager.get_cached_images.assert_awaited_once_with(pdf_processor.pdf_path)
        assert result == cached_paths

        # Verify no processing happened
        assert pdf_processor.pagesCount == 0
        pdf_processor.pdf_converter.convert_to_images.assert_not_called()

    @pytest.mark.asyncio
    async def test_execute_processing_pipeline_cache_miss(
            self,
            pdf_processor,
            mock_cache_manager,
            mock_pdf_converter,
            mock_cv_image
    ):
        """Test pipeline execution with cache miss"""
        # Replace cache manager
        pdf_processor.cache_manager = mock_cache_manager

        # Setup cache miss
        mock_cache_manager.get_cached_images.return_value = None

        # Setup image processing to return 2 pages
        mock_pdf_converter.convert_to_images.return_value = [
            (1, mock_cv_image, Mock()),
            (2, mock_cv_image, Mock())
        ]

        # Mock cv2 operations and file writing
        with patch('cv2.imwrite') as mock_imwrite, \
                patch('cv2.cvtColor') as mock_cvt_color, \
                patch('cv2.Canny') as mock_canny:
            mock_imwrite.return_value = True
            mock_cvt_color.return_value = mock_cv_image
            mock_canny.return_value = mock_cv_image

            # Execute pipeline
            result = await pdf_processor.execute_processing_pipeline()

            # Verify cache was checked
            mock_cache_manager.get_cached_images.assert_awaited_once_with(pdf_processor.pdf_path)

            # Verify processing happened
            mock_pdf_converter.convert_to_images.assert_called_once()

            # Verify cache was updated
            mock_cache_manager.cache_images.assert_awaited_once_with(
                pdf_path=pdf_processor.pdf_path,
                image_paths=pdf_processor.converted_image_paths
            )

            # Verify result contains paths
            assert len(result) == 2
            assert all(path.endswith('.jpg') for path in result)

    @pytest.mark.asyncio
    async def test_execute_processing_pipeline_edge_cases(
            self,
            sample_pdf_path,
            temp_output_dir
    ):
        """Test pipeline edge cases - simplified"""
        # Just test the cache miss case
        with patch.object(PDFConverter, 'convert_to_images') as mock_convert:
            # Set it to return an empty list
            mock_convert.return_value = []

            # Create processor (will use the patched PDFConverter)
            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir
            )

            # Mock cache
            mock_cache = AsyncMock()
            mock_cache.get_cached_images = AsyncMock(return_value=None)
            mock_cache.cache_images = AsyncMock()
            processor.cache_manager = mock_cache

            with patch('cv2.cvtColor'), patch('cv2.Canny'):
                result = await processor.execute_processing_pipeline()
                assert result == []

                mock_convert.assert_called_once()
                mock_cache.cache_images.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_execute_processing_pipeline_exception_handling(
            self,
            pdf_processor,
            mock_cache_manager,
            mock_pdf_converter
    ):
        """Test exception handling in processing pipeline"""
        # Replace cache manager
        pdf_processor.cache_manager = mock_cache_manager

        # Setup cache miss
        mock_cache_manager.get_cached_images.return_value = None

        # Mock convert_to_images to raise an exception
        mock_pdf_converter.convert_to_images.side_effect = RuntimeError("PDF conversion error")

        # Should raise the exception
        with pytest.raises(RuntimeError, match="PDF conversion error"):
            await pdf_processor.execute_processing_pipeline()

        # Cache should not be updated on error
        mock_cache_manager.cache_images.assert_not_awaited()

    def test_get_converted_image_paths(self, pdf_processor):
        """Test retrieval of converted image paths"""
        # Initially empty
        assert pdf_processor.get_converted_image_paths() == []

        # After setting paths
        test_paths = ["/path1.jpg", "/path2.jpg"]
        pdf_processor.converted_image_paths = test_paths
        assert pdf_processor.get_converted_image_paths() == test_paths

    def test_resolve_output_folder(self, sample_pdf_path):
        """Test output folder resolution"""
        # Create processor without output folder to test method directly
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter'):
            processor = PDFProcessor(sample_pdf_path)

            # Test with explicit folder
            assert processor._resolve_output_folder("/tmp/test") == "/tmp/test"

            # Test with None
            assert processor._resolve_output_folder(None) is None

            # Test with empty string
            assert processor._resolve_output_folder("") == ""

    def test_cleanup_on_remove_temp_files(
            self,
            sample_pdf_path,
            temp_output_dir
    ):
        """Test cleanup_temp_files is called based on remove_temp_files setting"""
        # Test case 1: remove_temp_files = True
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as MockPDFConverter:
            # Track calls
            cleanup_calls = []

            # Create mock with side effect to track calls
            mock_converter = Mock()

            def track_cleanup(output_folder):
                cleanup_calls.append(output_folder)

            # Setup generator
            mock_image = np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)
            mock_pil = Mock()

            def one_page():
                yield 1, mock_image, mock_pil

            mock_converter.convert_to_images = Mock(return_value=one_page())
            mock_converter.cleanup_temp_files = Mock(side_effect=track_cleanup)

            MockPDFConverter.return_value = mock_converter

            # Create processor
            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir,
                remove_temp_files=True  # Explicitly set to True
            )

            # Mock cv2
            with patch('cv2.imwrite', return_value=True):
                # Process
                results = list(processor.process_to_images())

                # Check
                assert len(results) == 1
                assert len(cleanup_calls) == 1
                assert cleanup_calls[0] == temp_output_dir

        # Test case 2: remove_temp_files = False
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as MockPDFConverter:
            cleanup_calls = []

            mock_converter = Mock()

            def track_cleanup(output_folder):
                cleanup_calls.append(output_folder)

            mock_image = np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)
            mock_pil = Mock()

            def one_page():
                yield 1, mock_image, mock_pil

            mock_converter.convert_to_images = Mock(return_value=one_page())
            mock_converter.cleanup_temp_files = Mock(side_effect=track_cleanup)

            MockPDFConverter.return_value = mock_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir,
                remove_temp_files=False  # Explicitly set to False
            )

            with patch('cv2.imwrite', return_value=True):
                results = list(processor.process_to_images())

                assert len(results) == 1
                assert len(cleanup_calls) == 0  # Should NOT be called

    def test_exception_handling_in_process_to_images(
            self,
            pdf_processor,
            mock_pdf_converter,
            mock_cv_image,
            mock_pil_image
    ):
        """Test exception handling in process_to_images"""

        # Test with exception in conversion
        def failing_generator():
            yield 1, mock_cv_image, mock_pil_image
            raise ValueError("Conversion failed")

        mock_pdf_converter.convert_to_images.return_value = failing_generator()

        with pytest.raises(ValueError, match="Conversion failed"):
            list(pdf_processor.process_to_images())

        # Cleanup should still be called even on exception
        mock_pdf_converter.cleanup_temp_files.assert_called_once()

    def test_large_number_of_pages(
            self,
            pdf_processor,
            mock_pdf_converter,
            mock_cv_image,
            mock_pil_image
    ):
        """Test processing many pages"""
        num_pages = 100

        # Create generator for many pages
        def many_pages():
            for i in range(1, num_pages + 1):
                yield i, mock_cv_image, mock_pil_image

        mock_pdf_converter.convert_to_images.return_value = many_pages()

        # Mock cv2.imwrite
        with patch('cv2.imwrite') as mock_imwrite:
            mock_imwrite.return_value = True

            # Process all pages
            results = list(pdf_processor.process_to_images())

            # Verify all pages processed
            assert len(results) == num_pages
            assert pdf_processor.pagesCount == num_pages
            assert len(pdf_processor.converted_image_paths) == num_pages

            # Verify cv2.imwrite was called for each page
            assert mock_imwrite.call_count == num_pages


class TestPDFProcessorIntegration:
    """Integration tests for PDFProcessor"""

    @pytest.fixture
    def real_pdf_sample(self, tmp_path):
        """Create a simple PDF for integration testing"""
        try:
            from reportlab.pdfgen import canvas
            from reportlab.lib.pagesizes import letter

            pdf_path = tmp_path / "sample.pdf"
            c = canvas.Canvas(str(pdf_path), pagesize=letter)

            # Add some content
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

    @pytest.mark.integration
    def test_integration_with_generated_pdf(self, real_pdf_sample, temp_output_dir):
        """Integration test with a generated PDF file"""
        # Don't mock anything for true integration test
        processor = PDFProcessor(
            pdf_path=real_pdf_sample,
            output_folder=temp_output_dir,
            dpi=150,
            file_format="jpg",
            quality=85
        )

        # Process all pages
        results = list(processor.process_to_images())

        # Verify something was processed
        assert len(results) == 2

        # Verify files were created
        for page_num, image in results:
            assert image is not None
            assert isinstance(image, np.ndarray)

            # Check if file was saved
            expected_path = os.path.join(temp_output_dir, f"page_{page_num:04d}.jpg")
            assert os.path.exists(expected_path)

            # Verify file is readable
            loaded_image = cv2.imread(expected_path)
            assert loaded_image is not None

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_full_async_pipeline_integration(self, real_pdf_sample, temp_output_dir):
        """Test full async pipeline with generated PDF"""
        # Create processor without mocking cache for integration test
        processor = PDFProcessor(
            pdf_path=real_pdf_sample,
            output_folder=temp_output_dir,
            dpi=150
        )

        # Mock only the cache manager to avoid external dependencies
        mock_cache = AsyncMock()
        mock_cache.get_cached_images.return_value = None
        mock_cache.cache_images.return_value = None
        processor.cache_manager = mock_cache

        # Execute async pipeline
        result = await processor.execute_processing_pipeline()

        # Verify result
        assert len(result) == 2
        assert all(path.endswith('.jpg') for path in result)
        assert all(os.path.exists(path) for path in result)

        # Verify cache was called
        mock_cache.get_cached_images.assert_awaited_once()
        mock_cache.cache_images.assert_awaited_once()


# ============================================================================
# Parameterized Tests (at module level to use module-level fixtures)
# ============================================================================

@pytest.mark.parametrize("file_format,quality", [
    ("jpg", 50),
    ("jpg", 95),
    ("png", 50),
    ("png", 95),
])
def test_different_formats_and_qualities(
        file_format,
        quality,
        sample_pdf_path,
        temp_output_dir,
        mock_cv_image,
        mock_pil_image,
        mock_pdf_converter
):
    """Parameterized test for different formats and qualities"""
    # Mock the PDFConverter in the processor
    with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
        mock_converter_class.return_value = mock_pdf_converter
        mock_pdf_converter.convert_to_images.return_value = [(1, mock_cv_image, mock_pil_image)]

        processor = PDFProcessor(
            pdf_path=sample_pdf_path,
            output_folder=temp_output_dir,
            file_format=file_format,
            quality=quality
        )

        # Mock cv2.imwrite
        with patch('cv2.imwrite') as mock_imwrite:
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
            self,
            sample_pdf_path,
            temp_output_dir,
            mock_cache_manager,
            mock_pdf_converter
    ):
        """Test that exceptions in process_to_images are propagated"""
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir
            )

            # Replace cache manager
            processor.cache_manager = mock_cache_manager
            mock_cache_manager.get_cached_images.return_value = None

            # Mock convert_to_images to raise a specific exception
            mock_pdf_converter.convert_to_images.side_effect = ValueError("PDF conversion error")

            # Should raise the exception
            with pytest.raises(ValueError, match="PDF conversion error"):
                await processor.execute_processing_pipeline()

            # Cache should not be updated on error
            mock_cache_manager.cache_images.assert_not_awaited()

    def test_process_to_images_no_images(
            self,
            sample_pdf_path,
            temp_output_dir,
            mock_pdf_converter
    ):
        """Test processing when PDF has no pages"""
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir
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
            mock_pil_image
    ):
        """Test handling of cv2.imwrite failure"""
        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=temp_output_dir
            )

            mock_pdf_converter.convert_to_images.return_value = [(1, mock_cv_image, mock_pil_image)]

            # Mock cv2.imwrite to fail
            with patch('cv2.imwrite') as mock_imwrite:
                mock_imwrite.return_value = False  # Indicates failure

                # Should still process without crashing
                results = list(processor.process_to_images())
                assert len(results) == 1
                # The path might still be added even if imwrite failed
                # This depends on the implementation

    def test_output_folder_creation(
            self,
            sample_pdf_path,
            temp_output_dir,
            mock_pdf_converter
    ):
        """Test that output folder is created if it doesn't exist"""
        # Create a subdirectory that doesn't exist yet
        nested_dir = os.path.join(temp_output_dir, "nested", "output")

        with patch('ocr_engine.pdf_processor.services.pdf_processor.PDFConverter') as mock_converter_class:
            mock_converter_class.return_value = mock_pdf_converter

            processor = PDFProcessor(
                pdf_path=sample_pdf_path,
                output_folder=nested_dir
            )

            mock_pdf_converter.convert_to_images.return_value = []

            # Initially directory shouldn't exist
            assert not os.path.exists(nested_dir)

            # Process should create the directory
            list(processor.process_to_images())

            # Directory should now exist
            assert os.path.exists(nested_dir)