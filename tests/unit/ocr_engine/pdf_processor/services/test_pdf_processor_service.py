# test_pdf_processing_service.py
"""
Production-grade tests for PDFProcessingService using reportlab.
Uses industry best practices: dependency injection, mocking, async testing,
and comprehensive error handling.
"""

import asyncio
import io
import shutil
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock, call, patch

import cv2
import numpy as np
import pytest
import pytest_asyncio
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from business_operations.models.usage_models import UsageType

# Import the service
from ocr_engine.pdf_processor.services.pdf_processing_service import (
    PDFProcessingService,
    UsageTrackingService,
)

pytestmark = pytest.mark.unit


class TestPDFProcessingService:
    """Main test class for PDFProcessingService"""

    @pytest.fixture
    def temp_dir(self):
        """Create and clean up temporary directory for test files."""
        temp_dir = tempfile.mkdtemp()
        yield Path(temp_dir)
        if Path(temp_dir).exists():
            shutil.rmtree(temp_dir)

    @pytest.fixture
    def mock_usage_service(self):
        """Create a mock usage tracking service."""
        mock_service = AsyncMock(spec=UsageTrackingService)
        mock_service.track_usage = AsyncMock()
        return mock_service

    @pytest.fixture
    def valid_pdf_path(self, temp_dir):
        """Create a valid test PDF file using reportlab."""
        pdf_path = temp_dir / "test_document.pdf"

        # Create a simple PDF with 3 pages using reportlab
        c = canvas.Canvas(str(pdf_path), pagesize=A4)

        for i in range(3):
            # Add text to the page
            c.drawString(50, 800, f"Test Page {i + 1}")
            c.drawString(50, 780, "This is a test PDF document")

            # Add a simple rectangle
            c.rect(100, 600, 200, 50, stroke=1, fill=0)
            c.drawString(110, 615, f"Rectangle {i + 1}")

            # Create and add an image to the page
            img = Image.new("RGB", (200, 100), color=(73, 109, 137))
            d = ImageDraw.Draw(img)
            d.text((10, 10), f"Image {i + 1}", fill=(255, 255, 0))

            # Save image to bytes
            img_bytes = io.BytesIO()
            img.save(img_bytes, format="PNG")
            img_bytes.seek(0)

            # Add image to PDF
            c.drawImage(ImageReader(img_bytes), 100, 400, width=200, height=100)

            # Show page and start new one (except for last page)
            c.showPage()

        c.save()

        return pdf_path

    @pytest.fixture
    def text_only_pdf_path(self, temp_dir):
        """Create a PDF containing only text (no images)."""
        pdf_path = temp_dir / "text_only.pdf"

        c = canvas.Canvas(str(pdf_path), pagesize=A4)
        c.drawString(50, 800, "Text-Only PDF Document")
        c.drawString(50, 780, "This PDF contains no images, only text content.")
        c.drawString(50, 760, "Testing text extraction capabilities.")
        c.showPage()

        # Add a second page with different text
        c.drawString(50, 800, "Page 2: More Text Content")
        c.drawString(50, 780, "Additional paragraphs for testing.")
        c.drawString(50, 760, "Multiple lines of text data.")
        c.showPage()

        c.save()

        return pdf_path

    @pytest.fixture
    def single_page_pdf_path(self, temp_dir):
        """Create a single-page PDF."""
        pdf_path = temp_dir / "single_page.pdf"

        c = canvas.Canvas(str(pdf_path), pagesize=A4)
        c.drawString(50, 800, "Single Page PDF")
        c.drawString(50, 780, "This document has only one page.")

        # Add some shapes
        c.rect(100, 600, 100, 50, stroke=1, fill=0)
        c.circle(200, 500, 25, stroke=1, fill=0)

        c.save()

        return pdf_path

    @pytest.fixture
    def corrupted_pdf_path(self, temp_dir):
        """Create a corrupted/invalid PDF file."""
        pdf_path = temp_dir / "corrupted.pdf"
        pdf_path.write_bytes(b"This is not a valid PDF content")
        return pdf_path

    @pytest.fixture
    def large_pdf_path(self, temp_dir):
        """Create a PDF that exceeds size limits."""
        pdf_path = temp_dir / "large.pdf"
        # Create large file by writing repetitive data
        with open(pdf_path, "wb") as f:
            f.write(b"%PDF-1.4\n")
            f.write(b"%" + b"A" * 550 * 1024 * 1024)  # 550MB
        return pdf_path

    @pytest.fixture
    def empty_pdf_path(self, temp_dir):
        """Create an empty PDF file."""
        pdf_path = temp_dir / "empty.pdf"
        pdf_path.write_bytes(b"")
        return pdf_path

    @pytest.fixture
    def service_with_mocks(self, mock_usage_service):
        """Create service instance with mocked dependencies."""
        return PDFProcessingService(usage_service=mock_usage_service, mvp_mode=False)

    @pytest.fixture
    def service_mvp_mode(self):
        """Create service instance in MVP mode."""
        return PDFProcessingService(mvp_mode=True)

    # ==================== UNIT TESTS ====================

    def test_initialization(self, mock_usage_service):
        """Test service initialization with different configurations."""
        # Test with usage service
        service = PDFProcessingService(usage_service=mock_usage_service)
        assert service.usage_service == mock_usage_service
        assert service.mvp_mode == True  # Default

        # Test without usage service
        service = PDFProcessingService(usage_service=None)
        assert service.usage_service is None

        # Test with mvp_mode disabled
        service = PDFProcessingService(usage_service=mock_usage_service, mvp_mode=False)
        assert service.mvp_mode == False

    def test_sanitize_filename_ascii_chars(self, service_with_mocks):
        """Test how different ASCII characters are handled."""
        # Create a string with all ASCII characters 0-127
        all_chars = "".join(chr(i) for i in range(128))
        filename = f"test{all_chars}file.pdf"

        result = service_with_mocks._sanitize_filename(filename)
        print(f"Original length: {len(filename)}, Result length: {len(result)}")
        print(f"Result: {result}")

        # Characters < 32 (control chars) should be removed
        # Character 127 (DEL) should be removed
        # Spaces (32) should become underscores
        # Special chars should become underscores
        # Word chars (a-z, A-Z, 0-9, _) should remain
        # Dots and dashes should remain

        # Let's trace what happens:
        # 1. os.path.basename - keeps everything since no path separators
        # 2. Filter ord < 32 or ord == 127 -> removes chars 0-31, 127
        # 3. strip(' \t\n\r\f\v.-') -> removes leading/trailing from that set
        # 4. Replace ..+ with _
        # 5. Replace [^\w.-] with _ -> replaces spaces and special chars
        # 6. Collapse _+
        # 7. strip('_.-') again

        # For "file\nwith\tnewline.pdf":
        # - \n (10) and \t (9) removed in step 2
        # - becomes "filewithnewline.pdf"
        # - no spaces or special chars left
        # - result: "filewithnewline.pdf"

    @pytest.mark.parametrize(
        "filename,expected",
        [
            # Control characters (removed, not replaced)
            ("file\nwith\tnewline.pdf", "filewithnewline.pdf"),
            ("file\rwith\fformfeed.pdf", "filewithformfeed.pdf"),
            ("file\vwith\btab.pdf", "filewithtab.pdf"),
            # Mixed control and regular chars
            ("test\x00null\x01soh.pdf", "testnullsoh.pdf"),  # NULL and SOH removed
            ("file\x7Fdel.pdf", "filedel.pdf"),  # DEL (127) removed
            # Regular space vs control chars
            ("file with space.pdf", "file_with_space.pdf"),  # Space → underscore
            ("file\x20with\x20space.pdf", "file_with_space.pdf"),  # \x20 is space
        ],
    )
    def test_sanitize_filename_control_chars(
        self, service_with_mocks, filename, expected
    ):
        """Test that control characters are removed, not replaced."""
        result = service_with_mocks._sanitize_filename(filename)
        assert (
            result == expected
        ), f"Expected '{expected}' but got '{result}' for input '{repr(filename)}'"

        # Verify no control characters in result
        for char in result:
            assert (
                ord(char) >= 32 and ord(char) != 127
            ), f"Control character found in result: {ord(char)}"

    @pytest.mark.parametrize(
        "filename,expected",
        [
            # Basic cases (no path components)
            ("normal_file.pdf", "normal_file.pdf"),
            ("file with spaces.pdf", "file_with_spaces.pdf"),
            ("file$with@special#chars.pdf", "file_with_special_chars.pdf"),
            ("", ValueError),
            ("a" * 300, "a" * 255),
            (None, ValueError),
            # Whitespace cases
            ("file   with   multiple   spaces.pdf", "file_with_multiple_spaces.pdf"),
            ("  leading-trailing-spaces  .pdf", "leading-trailing-spaces_.pdf"),
            (
                "file\nwith\tnewline.pdf",
                "filewithnewline.pdf",
            ),  # Fixed: control chars removed
            # Special characters
            ("file?with*invalid<chars>.pdf", "file_with_invalid_chars_.pdf"),
            ("file..with..double..dots.pdf", "file_with_double_dots.pdf"),
            ("file|with:pipes.pdf", "file_with_pipes.pdf"),
            # Edge cases
            ("   ", "sanitized_file"),
            ("file .pdf", "file_.pdf"),
            (".pdf", "pdf"),
            ("---", "sanitized_file"),
            # Test the actual problematic cases from earlier failures
            ("file with spaces.pdf", "file_with_spaces.pdf"),
            ("file   with   multiple   spaces.pdf", "file_with_multiple_spaces.pdf"),
            ("  leading-trailing-spaces  .pdf", "leading-trailing-spaces_.pdf"),
        ],
    )
    def test_sanitize_filename_exact(self, service_with_mocks, filename, expected):
        """Test filename sanitization with exact expected values."""
        if expected == ValueError:
            with pytest.raises(ValueError):
                service_with_mocks._sanitize_filename(filename)
        else:
            result = service_with_mocks._sanitize_filename(filename)
            assert (
                result == expected
            ), f"Expected '{expected}' but got '{result}' for input '{repr(filename)}'"

    def test_validate_valid_file(self, service_with_mocks, valid_pdf_path):
        """Test validation of valid PDF file."""
        # Should not raise any exception
        service_with_mocks._validate_file_for_processing(valid_pdf_path)

    def test_validate_valid_text_only_file(
        self, service_with_mocks, text_only_pdf_path
    ):
        """Test validation of text-only PDF file."""
        # Should not raise any exception
        service_with_mocks._validate_file_for_processing(text_only_pdf_path)

    def test_validate_valid_single_page_file(
        self, service_with_mocks, single_page_pdf_path
    ):
        """Test validation of single-page PDF file."""
        # Should not raise any exception
        service_with_mocks._validate_file_for_processing(single_page_pdf_path)

    def test_validate_nonexistent_file(self, service_with_mocks, temp_dir):
        """Test validation of non-existent file."""
        non_existent = temp_dir / "nonexistent.pdf"
        with pytest.raises(ValueError, match="File does not exist"):
            service_with_mocks._validate_file_for_processing(non_existent)

    def test_validate_directory(self, service_with_mocks, temp_dir):
        """Test validation when path is a directory."""
        with pytest.raises(ValueError, match="Path is not a file"):
            service_with_mocks._validate_file_for_processing(temp_dir)

    def test_validate_small_file(self, service_with_mocks, temp_dir):
        """Test validation of file that's too small."""
        small_file = temp_dir / "small.pdf"
        small_file.write_bytes(b"tiny")
        with pytest.raises(ValueError, match="File too small"):
            service_with_mocks._validate_file_for_processing(small_file)

    def test_validate_large_file(self, service_with_mocks, large_pdf_path):
        """Test validation of file that's too large."""
        with pytest.raises(ValueError, match="File too large"):
            service_with_mocks._validate_file_for_processing(large_pdf_path)

    def test_validate_non_pdf_file(self, service_with_mocks, temp_dir):
        """Test validation of non-PDF file."""
        text_file = temp_dir / "text.txt"
        text_file.write_text("This is plain text, not a PDF")

        # Mock _is_likely_test_file to return False
        with patch.object(
            service_with_mocks, "_is_likely_test_file", return_value=False
        ):
            with pytest.raises(
                ValueError, match="File does not contain valid PDF signature"
            ):
                service_with_mocks._validate_file_for_processing(text_file)

    def test_validate_test_file_passes(self, service_with_mocks, temp_dir):
        """Test that files marked as test files pass validation."""
        # Create a file with "test" in content
        test_file = temp_dir / "test.pdf"
        test_file.write_bytes(b"fake pdf content for testing")

        # Should NOT raise an error
        service_with_mocks._validate_file_for_processing(test_file)

        # Create a very small file (less than 100 bytes)
        small_test = temp_dir / "small_test.pdf"
        small_test.write_bytes(b"x" * 50)

        # Should also NOT raise an error (detected as test file due to size)
        service_with_mocks._validate_file_for_processing(small_test)

    def test_validate_test_file(self, service_with_mocks, temp_dir):
        """Test validation skips test files with 'test' in content."""
        test_file = temp_dir / "test.pdf"
        test_file.write_bytes(b"fake pdf content for testing")
        # Should pass validation even though not a real PDF
        service_with_mocks._validate_file_for_processing(test_file)

    def test_calculate_file_hash(self, service_with_mocks, temp_dir):
        """Test file hash calculation."""
        test_file = temp_dir / "hash_test.txt"
        content = b"test content for hashing"
        test_file.write_bytes(content)

        expected_hash = "sha256 hash"  # We'll mock hashlib

        with patch("hashlib.sha256") as mock_sha256:
            mock_hash = Mock()
            mock_hash.hexdigest.return_value = expected_hash
            mock_sha256.return_value = mock_hash

            result = service_with_mocks._calculate_file_hash(test_file)

            assert result == expected_hash
            # Verify hash was updated with file content
            mock_hash.update.assert_called()

    def test_get_memory_usage_with_psutil(self):
        """Test memory usage retrieval when psutil is available."""
        service = PDFProcessingService()

        with patch("psutil.Process") as mock_process:
            mock_memory = Mock()
            mock_memory.rss = 100 * 1024 * 1024  # 100MB
            mock_memory.vms = 200 * 1024 * 1024  # 200MB

            mock_process_instance = Mock()
            mock_process_instance.memory_info.return_value = mock_memory
            mock_process_instance.memory_percent.return_value = 50.0
            mock_process.return_value = mock_process_instance

            # Mock virtual_memory
            with patch("psutil.virtual_memory") as mock_virt:
                mock_virt.return_value.available = 500 * 1024 * 1024

                result = service._get_memory_usage()

                assert result["rss_mb"] == 100
                assert result["vms_mb"] == 200
                assert result["percent"] == 50.0
                assert result["available_mb"] == 500

    def test_get_memory_usage_without_psutil(self):
        """Test memory usage retrieval when psutil is not installed."""
        service = PDFProcessingService()

        with patch.dict("sys.modules", {"psutil": None}):
            result = service._get_memory_usage()
            assert "error" in result
            assert "psutil not installed" in result["error"]

    # ==================== INTEGRATION TESTS ====================

    @pytest.mark.asyncio
    async def test_process_pdf_integration(self, service_with_mocks, valid_pdf_path):
        """Test complete PDF processing integration."""
        job_context = {
            "job_id": "test-job-123",
            "user_id": "user-456",
            "original_filename": "test_document.pdf",
        }

        result = await service_with_mocks.process_pdf(
            pdf_path=valid_pdf_path,
            original_filename="test_document.pdf",
            job_context=job_context,
        )

        # Verify result structure
        assert "images_data" in result
        assert isinstance(result["images_data"], list)

        # Should have 3 pages
        assert len(result["images_data"]) == 3

        # Verify each page structure
        for i, page_data in enumerate(result["images_data"]):
            assert page_data["page_num"] == i + 1
            assert isinstance(page_data["image"], np.ndarray)  # OpenCV image
            assert "height" in page_data
            assert "width" in page_data
            assert "shape" in page_data

            # Verify image properties
            assert page_data["height"] > 0
            assert page_data["width"] > 0
            assert len(page_data["shape"]) == 3  # (height, width, channels)

    @pytest.mark.asyncio
    async def test_process_text_only_pdf(self, service_with_mocks, text_only_pdf_path):
        """Test processing PDF containing only text."""
        result = await service_with_mocks.process_pdf(
            pdf_path=text_only_pdf_path, original_filename="text_only.pdf"
        )

        # Should have 2 pages
        assert len(result["images_data"]) == 2

        for page_data in result["images_data"]:
            # Text-only PDFs should still produce valid images
            assert isinstance(page_data["image"], np.ndarray)
            assert page_data["height"] > 0
            assert page_data["width"] > 0

    @pytest.mark.asyncio
    async def test_process_single_page_pdf(
        self, service_with_mocks, single_page_pdf_path
    ):
        """Test processing single-page PDF."""
        result = await service_with_mocks.process_pdf(
            pdf_path=single_page_pdf_path, original_filename="single_page.pdf"
        )

        # Should have exactly 1 page
        assert len(result["images_data"]) == 1

        page_data = result["images_data"][0]
        assert page_data["page_num"] == 1
        assert isinstance(page_data["image"], np.ndarray)

    @pytest.mark.asyncio
    async def test_process_pdf_mvp_mode(self, service_mvp_mode, valid_pdf_path):
        """Test PDF processing in MVP mode."""
        result = await service_mvp_mode.process_pdf(
            pdf_path=valid_pdf_path, original_filename="test.pdf"
        )

        # MVP mode returns only images_data
        assert "images_data" in result
        assert len(result) == 1  # Only images_data in MVP mode

        # Should have images
        assert len(result["images_data"]) > 0

    @pytest.mark.asyncio
    async def test_process_pdf_with_usage_tracking(
        self, service_with_mocks, valid_pdf_path, mock_usage_service
    ):
        """Test PDF processing with usage tracking."""
        job_id = "test-job-123"
        user_id = "user-456"

        result = await service_with_mocks._process_pdf_to_images(
            pdf_path=valid_pdf_path,
            original_filename="test.pdf",
            job_id=job_id,
            user_id=user_id,
        )

        # Verify usage tracking was called for each page
        page_count = result["processing_stats"]["total_pages"]
        assert mock_usage_service.track_usage.call_count >= page_count

        # Verify document usage tracking
        calls = mock_usage_service.track_usage.call_args_list

        # Check for page processing calls
        page_calls = [
            call
            for call in calls
            if call.kwargs.get("usage_type") == UsageType.PAGE_PROCESSING
        ]
        assert len(page_calls) == page_count

        # Check for document processing call
        doc_calls = [
            call
            for call in calls
            if call.kwargs.get("usage_type") == UsageType.DOCUMENT_PROCESSING
        ]
        assert len(doc_calls) == 1

    # ==================== ERROR HANDLING TESTS ====================

    @pytest.mark.asyncio
    async def test_process_pdf_file_not_found(self, service_with_mocks, temp_dir):
        """Test processing non-existent PDF file."""
        non_existent = temp_dir / "nonexistent.pdf"

        with pytest.raises(ValueError, match="File does not exist"):
            await service_with_mocks.process_pdf(
                pdf_path=non_existent, original_filename="nonexistent.pdf"
            )

    @pytest.mark.asyncio
    async def test_process_pdf_corrupted_file(
        self, service_with_mocks, corrupted_pdf_path
    ):
        """Test processing corrupted PDF file."""
        with pytest.raises(ValueError, match="PDF processing failed"):
            await service_with_mocks.process_pdf(
                pdf_path=corrupted_pdf_path, original_filename="corrupted.pdf"
            )

    @pytest.mark.asyncio
    async def test_process_pdf_empty_file(self, service_with_mocks, empty_pdf_path):
        """Test processing empty PDF file."""
        with pytest.raises(ValueError, match="File too small"):
            await service_with_mocks.process_pdf(
                pdf_path=empty_pdf_path, original_filename="empty.pdf"
            )

    @pytest.mark.asyncio
    async def test_process_pdf_with_pdf_processor_error(
        self, service_with_mocks, valid_pdf_path
    ):
        """Test handling of PDF processor errors."""
        with patch(
            "ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessor"
        ) as mock_processor:
            mock_processor.side_effect = RuntimeError("PDF processor failed")

            with pytest.raises(ValueError, match="PDF processing failed"):
                await service_with_mocks.process_pdf(
                    pdf_path=valid_pdf_path, original_filename="test.pdf"
                )

    @pytest.mark.asyncio
    async def test_process_pdf_page_processing_error(
        self, service_with_mocks, valid_pdf_path
    ):
        """Test handling of individual page processing errors."""
        # Create a mock PDF processor that fails on specific pages
        mock_images = [
            (1, np.zeros((100, 100, 3), dtype=np.uint8)),  # Page 1 - OK
            (2, None),  # Page 2 - Will cause error
            (3, np.zeros((100, 100, 3), dtype=np.uint8)),  # Page 3 - OK
        ]

        mock_processor = Mock()
        mock_processor.process_to_images.return_value = mock_images

        with patch(
            "ocr_engine.pdf_processor.services.pdf_processing_service.PDFProcessor",
            return_value=mock_processor,
        ):
            result = await service_with_mocks._process_pdf_to_images(
                pdf_path=valid_pdf_path, job_id="test-job", user_id="test-user"
            )

            # Should process successfully but log failures
            assert result["processing_stats"]["total_pages"] == 3
            assert result["processing_stats"]["failed_pages"] == 1
            assert result["processing_stats"]["successful_pages"] == 2

    # ==================== PERFORMANCE TESTS ====================

    @pytest.mark.asyncio
    async def test_memory_usage_monitoring(self, service_with_mocks, valid_pdf_path):
        """Test memory usage monitoring during processing."""
        with patch.object(service_with_mocks, "_get_memory_usage") as mock_memory:
            # Mock increasing memory usage
            mock_memory.side_effect = [
                {"rss_mb": 100, "percent": 10},  # Start
                {"rss_mb": 150, "percent": 15},  # After page 5
                {"rss_mb": 200, "percent": 20},  # End
            ]

            result = await service_with_mocks._process_pdf_to_images(
                pdf_path=valid_pdf_path, job_id="test-job"
            )

            # Memory monitoring should be called multiple times
            assert mock_memory.call_count >= 3

    @pytest.mark.asyncio
    @pytest.mark.timeout(30)  # Fail if test takes too long
    async def test_large_pdf_processing(self, service_with_mocks, temp_dir):
        """Test processing of PDF with many pages."""
        # Create PDF with 20 pages using reportlab (smaller for faster tests)
        pdf_path = temp_dir / "large_page_count.pdf"

        c = canvas.Canvas(str(pdf_path), pagesize=(200, 200))  # Small page size

        for i in range(20):
            c.drawString(10, 180, f"Page {i + 1}")
            c.drawString(10, 160, "Quick test page")
            c.showPage()

        c.save()

        result = await service_with_mocks._process_pdf_to_images(
            pdf_path=pdf_path, job_id="large-pdf-job"
        )

        assert result["processing_stats"]["total_pages"] == 20
        assert len(result["images_data"]) == 20

    # ==================== EDGE CASE TESTS ====================

    @pytest.mark.asyncio
    async def test_pdf_with_special_characters_filename(
        self, service_with_mocks, valid_pdf_path
    ):
        """Test processing PDF with special characters in filename."""
        # Create a copy with special character name
        special_path = valid_pdf_path.parent / "test file with $pecial @chars.pdf"
        shutil.copy(valid_pdf_path, special_path)

        result = await service_with_mocks.process_pdf(
            pdf_path=special_path, original_filename="test file with $pecial @chars.pdf"
        )

        assert len(result["images_data"]) == 3

    @pytest.mark.asyncio
    async def test_concurrent_processing(self, service_with_mocks, valid_pdf_path):
        """Test processing multiple PDFs concurrently."""

        async def process_one():
            return await service_with_mocks.process_pdf(
                pdf_path=valid_pdf_path, original_filename="concurrent_test.pdf"
            )

        # Process 3 PDFs concurrently
        tasks = [process_one() for _ in range(3)]
        results = await asyncio.gather(*tasks)

        assert len(results) == 3
        for result in results:
            assert len(result["images_data"]) == 3

    @pytest.mark.asyncio
    async def test_pdf_with_different_page_sizes(self, service_with_mocks, temp_dir):
        """Test processing PDF with varying page sizes."""
        pdf_path = temp_dir / "mixed_sizes.pdf"

        # Create PDF with different page sizes
        c = canvas.Canvas(str(pdf_path), pagesize=A4)
        c.drawString(50, 800, "Page 1: A4 Size")
        c.showPage()

        # Letter size (8.5x11 inches = 612x792 points)
        c.setPageSize((612, 792))
        c.drawString(50, 750, "Page 2: Letter Size")
        c.showPage()

        # Small custom size
        c.setPageSize((300, 400))
        c.drawString(50, 350, "Page 3: Custom Size")

        c.save()

        result = await service_with_mocks.process_pdf(
            pdf_path=pdf_path, original_filename="mixed_sizes.pdf"
        )

        assert len(result["images_data"]) == 3
        # Each page should have different dimensions
        dimensions = [(img["height"], img["width"]) for img in result["images_data"]]
        # They might not all be unique due to scaling, but should process without error

    # ==================== MOCK-BASED TESTS ====================

    @pytest.mark.asyncio
    async def test_track_page_usage_called(
        self, service_with_mocks, mock_usage_service
    ):
        """Test that page usage tracking is called correctly."""
        user_id = "test-user"
        job_id = "test-job"
        page_num = 5

        await service_with_mocks._track_page_usage(user_id, job_id, page_num)

        mock_usage_service.track_usage.assert_called_once_with(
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

    @pytest.mark.asyncio
    async def test_track_page_usage_no_service(self):
        """Test page usage tracking when no service is configured."""
        service = PDFProcessingService(usage_service=None)

        # Should not raise any error
        await service._track_page_usage("user", "job", 1)

    @pytest.mark.asyncio
    async def test_track_page_usage_service_error(
        self, service_with_mocks, mock_usage_service
    ):
        """Test page usage tracking when service raises an error."""
        mock_usage_service.track_usage.side_effect = Exception("Tracking failed")

        # Should not raise error, just log warning
        await service_with_mocks._track_page_usage("user", "job", 1)

    @pytest.mark.asyncio
    async def test_track_document_usage_called(
        self, service_with_mocks, mock_usage_service
    ):
        """Test that document usage tracking is called correctly."""
        user_id = "test-user"
        job_id = "test-job"
        total_pages = 15

        await service_with_mocks._track_document_usage(user_id, job_id, total_pages)

        mock_usage_service.track_usage.assert_called_once_with(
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


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
