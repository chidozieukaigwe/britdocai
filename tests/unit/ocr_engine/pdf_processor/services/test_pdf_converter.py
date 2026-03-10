# tests/unit/ocr_engine/pdf_processor/services/test_pdf_converter.py
import os
import shutil
import tempfile
from unittest.mock import MagicMock, Mock, call, patch

import cv2
import numpy as np
import pytest
from PIL import Image

from ocr_engine.pdf_processor.contracts.ipdf_converter import IPDFConverter
from ocr_engine.pdf_processor.services.pdf_converter import PDFConverter

pytestmark = pytest.mark.unit


class MockPILImage:
    """Mock PIL Image for testing"""

    def __init__(self, width=100, height=100):
        self.size = (width, height)
        self.mode = "RGB"
        self._array = np.zeros((height, width, 3), dtype=np.uint8)
        self._array[:, :, 0] = 255  # Red in RGB

    def __array__(self):
        return self._array.copy()


@pytest.fixture
def converter():
    """Create a PDFConverter instance"""
    return PDFConverter()


@pytest.fixture
def mock_pil_image():
    """Create a mock PIL Image"""
    return MockPILImage()


@pytest.fixture
def temp_output_folder():
    """Create a temporary output folder"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir, ignore_errors=True)


# Note: We need to patch where convert_from_path is USED in the PDFConverter class
# Since PDFConverter has: from pdf2image import convert_from_path
# We patch 'ocr_engine.pdf_processor.services.pdf_converter.convert_from_path'


class TestConvertToImages:
    """Test the convert_to_images method"""

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_converts_pdf_to_images_successfully(
        self, mock_convert_from_path, converter, mock_pil_image
    ):
        """Test successful PDF to image conversion"""
        # Setup mock
        mock_convert_from_path.return_value = [mock_pil_image, mock_pil_image]

        pdf_path = "/path/to/test.pdf"
        results = list(converter.convert_to_images(pdf_path, dpi=300))

        # Verify conversion was called correctly
        mock_convert_from_path.assert_called_once_with(
            pdf_path=pdf_path, dpi=300, output_folder=None, first_page=1, last_page=None
        )

        # Verify results
        assert len(results) == 2
        for i, (page_num, opencv_img, pil_img) in enumerate(results, 1):
            assert page_num == i
            assert pil_img == mock_pil_image
            assert isinstance(opencv_img, np.ndarray)
            assert opencv_img.shape == (100, 100, 3)
            # Verify color conversion from RGB to BGR
            # Original: Red in RGB = (255, 0, 0)
            # After BGR conversion: Red in BGR = (0, 0, 255)
            assert opencv_img[0, 0, 0] == 0  # Blue channel
            assert opencv_img[0, 0, 1] == 0  # Green channel
            assert opencv_img[0, 0, 2] == 255  # Red channel in BGR

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_with_custom_output_folder(
        self, mock_convert_from_path, converter, mock_pil_image
    ):
        """Test conversion with custom output folder"""
        # Setup mock
        mock_convert_from_path.return_value = [mock_pil_image]

        output_folder = "/custom/output"
        # Convert generator to list to consume it
        results = list(
            converter.convert_to_images("/test.pdf", output_folder=output_folder)
        )

        # Verify the mock was called
        mock_convert_from_path.assert_called_once_with(
            pdf_path="/test.pdf",
            dpi=300,
            output_folder=output_folder,
            first_page=1,
            last_page=None,
        )

        # Verify we got results
        assert len(results) == 1

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_with_custom_dpi(self, mock_convert_from_path, converter, mock_pil_image):
        """Test conversion with custom DPI setting"""
        # Setup mock
        mock_convert_from_path.return_value = [mock_pil_image]

        results = list(converter.convert_to_images("/test.pdf", dpi=150))

        mock_convert_from_path.assert_called_once_with(
            pdf_path="/test.pdf",
            dpi=150,
            output_folder=None,
            first_page=1,
            last_page=None,
        )
        assert len(results) == 1

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_file_format_and_quality_parameters(
        self, mock_convert_from_path, converter, mock_pil_image
    ):
        """Test that file_format and quality parameters are accepted"""
        mock_convert_from_path.return_value = [mock_pil_image]

        # Should not raise errors even though parameters might not be used
        results = list(
            converter.convert_to_images("/test.pdf", file_format="png", quality=80)
        )

        assert len(results) == 1
        mock_convert_from_path.assert_called_once_with(
            pdf_path="/test.pdf",
            dpi=300,
            output_folder=None,
            first_page=1,
            last_page=None,
        )

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_empty_pdf(self, mock_convert_from_path, converter):
        """Test handling of empty PDF (no pages)"""
        mock_convert_from_path.return_value = []

        results = list(converter.convert_to_images("/test.pdf"))

        assert len(results) == 0
        mock_convert_from_path.assert_called_once()

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_conversion_error_propagation(self, mock_convert_from_path, converter):
        """Test that conversion errors are properly propagated"""
        mock_convert_from_path.side_effect = Exception("PDF conversion failed")

        with pytest.raises(Exception, match="PDF conversion failed"):
            list(converter.convert_to_images("/test.pdf"))

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    @patch("ocr_engine.pdf_processor.services.pdf_converter.cv2.cvtColor")
    @patch("builtins.print")
    def test_image_processing_error_handling(
        self,
        mock_print,
        mock_cvt_color,
        mock_convert_from_path,
        converter,
        mock_pil_image,
    ):
        """Test error handling during image processing"""
        mock_convert_from_path.return_value = [mock_pil_image]

        # Mock cv2.cvtColor to raise an error
        error_message = "Color conversion failed"
        mock_cvt_color.side_effect = Exception(error_message)

        # The original exception is re-raised, so we should catch that
        with pytest.raises(Exception, match=error_message):
            list(converter.convert_to_images("/test.pdf"))

        # Verify error was printed with the page number
        mock_print.assert_called_once()
        call_args = mock_print.call_args[0][0]
        assert "Error processing page 1" in call_args
        assert error_message in call_args

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    @patch("ocr_engine.pdf_processor.services.pdf_converter.np.array")
    @patch("builtins.print")
    def test_numpy_conversion_error(
        self,
        mock_print,
        mock_np_array,
        mock_convert_from_path,
        converter,
        mock_pil_image,
    ):
        """Test error handling when numpy array conversion fails"""
        mock_convert_from_path.return_value = [mock_pil_image]

        # Mock np.array to raise an error
        error_message = "Numpy conversion failed"
        mock_np_array.side_effect = Exception(error_message)

        with pytest.raises(Exception, match=error_message):
            list(converter.convert_to_images("/test.pdf"))

        # Verify error was printed
        mock_print.assert_called_once()
        call_args = mock_print.call_args[0][0]
        assert "Error processing page 1" in call_args
        assert error_message in call_args

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_yields_correct_page_numbers(
        self, mock_convert_from_path, converter, mock_pil_image
    ):
        """Test that page numbers start from 1 and increment correctly"""
        mock_convert_from_path.return_value = [
            mock_pil_image,
            mock_pil_image,
            mock_pil_image,
        ]

        results = list(converter.convert_to_images("/test.pdf"))

        assert [page_num for page_num, _, _ in results] == [1, 2, 3]

    @patch("ocr_engine.pdf_processor.services.pdf_converter.convert_from_path")
    def test_large_number_of_pages(
        self, mock_convert_from_path, converter, mock_pil_image
    ):
        """Test handling of PDFs with many pages"""
        # Create 100 mock images
        mock_images = [mock_pil_image for _ in range(100)]
        mock_convert_from_path.return_value = mock_images

        results = list(converter.convert_to_images("/large.pdf"))

        assert len(results) == 100
        for page_num, _, _ in results:
            assert 1 <= page_num <= 100


class TestCleanupTempFiles:
    """Test the cleanup_temp_files method"""

    def test_cleans_up_ppm_files(self, converter, temp_output_folder):
        """Test that PPM files are cleaned up"""
        # Create test files
        test_files = [
            "image1.ppm",
            "image2.PPM",  # uppercase
            "image3.jpg",
            "document.pdf",
            "other.txt",
        ]

        for filename in test_files:
            filepath = os.path.join(temp_output_folder, filename)
            with open(filepath, "w") as f:
                f.write("test content")

        # Run cleanup
        converter.cleanup_temp_files(temp_output_folder)

        # Verify only PPM files were removed (case-insensitive)
        remaining_files = set(os.listdir(temp_output_folder))
        expected_remaining = {"image3.jpg", "document.pdf", "other.txt"}

        assert remaining_files == expected_remaining

    def test_handles_nonexistent_directory(self, converter):
        """Test cleanup on non-existent directory"""
        # Should not raise an error
        converter.cleanup_temp_files("/nonexistent/path")

    @patch("os.remove")
    def test_handles_permission_errors(
        self, mock_remove, converter, temp_output_folder
    ):
        """Test cleanup handles permission errors gracefully"""
        # Create a PPM file
        ppm_file = os.path.join(temp_output_folder, "test.ppm")
        with open(ppm_file, "w") as f:
            f.write("test")

        # Mock os.remove to raise permission error
        mock_remove.side_effect = PermissionError("Permission denied")

        # Should not raise, just print error
        converter.cleanup_temp_files(temp_output_folder)

        # Verify os.remove was attempted
        mock_remove.assert_called()

    def test_empty_directory(self, converter, temp_output_folder):
        """Test cleanup on empty directory"""
        # Should not raise any errors
        converter.cleanup_temp_files(temp_output_folder)

        assert os.path.exists(temp_output_folder)


class TestInterfaceCompliance:
    """Test that PDFConverter properly implements the interface"""

    def test_implements_interface(self):
        """Test that PDFConverter implements the IPDFConverter interface"""
        converter = PDFConverter()
        assert isinstance(converter, IPDFConverter)

    def test_has_required_methods(self):
        """Test that all required methods exist"""
        converter = PDFConverter()

        assert hasattr(converter, "convert_to_images")
        assert hasattr(converter, "cleanup_temp_files")

        # Check they are callable
        assert callable(converter.convert_to_images)
        assert callable(converter.cleanup_temp_files)

        # Check method signatures
        import inspect

        sig = inspect.signature(converter.convert_to_images)
        params = list(sig.parameters.keys())
        assert "pdf_path" in params
        assert "dpi" in params
        assert "output_folder" in params
        assert "file_format" in params
        assert "quality" in params


# Alternative: Using pytest-mock fixture for cleaner mocking
class TestWithPytestMock:
    """Tests using pytest-mock fixture"""

    def test_conversion_with_pytest_mock(self, mocker, converter):
        """Test using pytest-mock fixture for cleaner code"""
        # Mock convert_from_path
        mock_convert = mocker.patch(
            "ocr_engine.pdf_processor.services.pdf_converter.convert_from_path"
        )

        # Create mock PIL image
        mock_image = MockPILImage()
        mock_convert.return_value = [mock_image]

        # Execute
        results = list(converter.convert_to_images("/test.pdf", dpi=400))

        # Verify
        assert len(results) == 1
        mock_convert.assert_called_once_with(
            pdf_path="/test.pdf",
            dpi=400,
            output_folder=None,
            first_page=1,
            last_page=None,
        )

    def test_error_handling_with_pytest_mock(self, mocker, converter):
        """Test error handling using pytest-mock"""
        mock_convert = mocker.patch(
            "ocr_engine.pdf_processor.services.pdf_converter.convert_from_path"
        )
        mock_convert.side_effect = RuntimeError("Failed to read PDF")

        with pytest.raises(RuntimeError, match="Failed to read PDF"):
            list(converter.convert_to_images("/test.pdf"))


# Helper function to run specific test scenarios
def run_specific_test():
    """Helper to run a specific test scenario"""
    converter = PDFConverter()

    # Test basic functionality
    with patch(
        "ocr_engine.pdf_processor.services.pdf_converter.convert_from_path"
    ) as mock_convert:
        mock_image = MockPILImage()
        mock_convert.return_value = [mock_image]

        results = list(converter.convert_to_images("/test.pdf"))
        print(f"Test passed: {len(results)} images converted")


if __name__ == "__main__":
    run_specific_test()
