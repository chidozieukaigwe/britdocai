# test_pdf_image_cache_manager.py
"""
Production-grade tests for PDFImageCacheManager.
Comprehensive test coverage including edge cases, error handling, and async behavior.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch, call
from pathlib import Path
import logging
from datetime import datetime, timedelta

# Import the module to test
from ocr_engine.pdf_processor.cache.pdf_image_cache_manager import PDFImageCacheManager


pytestmark = pytest.mark.unit

# ============================================================================
# FIXTURES
# ============================================================================

@pytest.fixture
def mock_cache_service():
    """Create a mock CacheService with all required methods"""
    cache_service = AsyncMock()
    cache_service._global_cache_disabled = False

    # Mock all async methods
    cache_service.get_cached_images = AsyncMock()
    cache_service.cache_images = AsyncMock()
    cache_service.delete_cached_images = AsyncMock()
    cache_service.clear_namespace = AsyncMock()
    cache_service.get_namespace_stats = AsyncMock()

    return cache_service


@pytest.fixture
def cache_manager(mock_cache_service):
    """Create a PDFImageCacheManager with mocked dependencies"""
    return PDFImageCacheManager(cache_service=mock_cache_service)


@pytest.fixture
def sample_pdf_path():
    """Sample PDF path for testing"""
    return "/path/to/test/document.pdf"


@pytest.fixture
def sample_image_paths():
    """Sample image paths for testing"""
    return [
        "/tmp/test_page_1.png",
        "/tmp/test_page_2.png",
        "/tmp/test_page_3.png"
    ]


@pytest.fixture
def mock_dependencies():
    """Mock external dependencies"""
    with patch('ocr_engine.pdf_processor.cache.pdf_image_cache_manager.logger') as mock_logger:
        yield {
            'logger': mock_logger
        }


# ============================================================================
# TEST CLASSES
# ============================================================================

class TestPDFImageCacheManagerInitialization:
    """Test PDFImageCacheManager initialization and setup"""

    def test_init_with_cache_service(self, mock_cache_service):
        """Test initialization with provided cache service"""
        # Act
        manager = PDFImageCacheManager(cache_service=mock_cache_service)

        # Assert
        assert manager.cache_service == mock_cache_service
        assert not manager._initialized

    def test_init_without_cache_service(self):
        """Test initialization without cache service"""
        # Act
        manager = PDFImageCacheManager()

        # Assert
        assert manager.cache_service is None
        assert not manager._initialized

    @pytest.mark.asyncio
    async def test_ensure_initialized_with_service(self, mock_cache_service):
        """Test _ensure_initialized with existing cache service"""
        # Arrange
        manager = PDFImageCacheManager(cache_service=mock_cache_service)

        # Act
        await manager._ensure_initialized()

        # Assert
        assert manager._initialized
        assert manager.cache_service == mock_cache_service

    @pytest.mark.asyncio
    async def test_ensure_initialized_without_service(self):
        """Test _ensure_initialized without cache service"""
        # Arrange
        manager = PDFImageCacheManager()

        # Mock get_cache_service from dependencies.py
        mock_service = AsyncMock()
        mock_service._global_cache_disabled = False

        # PATCH THE SOURCE, not the import location
        with patch('ocr_engine.config.dependencies.get_cache_service',
                   AsyncMock(return_value=mock_service)):
            # Act
            await manager._ensure_initialized()

            # Assert
            assert manager._initialized
            assert manager.cache_service == mock_service

    @pytest.mark.asyncio
    async def test_ensure_initialized_service_not_available(self):
        """Test _ensure_initialized when cache service is not available"""
        # Arrange
        manager = PDFImageCacheManager()

        # Patch the source
        with patch('ocr_engine.config.dependencies.get_cache_service',
                   AsyncMock(return_value=None)):
            # Act & Assert
            with pytest.raises(RuntimeError, match="Cache service not available"):
                await manager._ensure_initialized()

    @pytest.mark.asyncio
    async def test_create_factory_method(self):
        """Test the create() factory method"""
        # Arrange
        mock_service = AsyncMock()
        mock_service._global_cache_disabled = False

        # Patch the source
        with patch('ocr_engine.config.dependencies.get_cache_service',
                   AsyncMock(return_value=mock_service)):
            # Act
            manager = await PDFImageCacheManager.create()

            # Assert
            assert isinstance(manager, PDFImageCacheManager)
            assert manager.cache_service == mock_service
            assert manager._initialized

    @pytest.mark.asyncio
    async def test_create_factory_method_failure(self):
        """Test create() factory method when initialization fails"""
        # Arrange
        with patch('ocr_engine.config.dependencies.get_cache_service',
                   AsyncMock(side_effect=Exception("Connection failed"))):
            # Also patch logger
            with patch('ocr_engine.pdf_processor.cache.pdf_image_cache_manager.logger') as mock_logger:
                # Act
                manager = await PDFImageCacheManager.create()

                # Assert
                assert isinstance(manager, PDFImageCacheManager)
                assert manager.cache_service is None
                assert not manager._initialized

                # Verify error was logged
                mock_logger.error.assert_called_once()


class TestGetCachedImages:
    """Test get_cached_images method"""

    @pytest.fixture
    def cache_manager(self, mock_cache_service):
        """Create a PDFImageCacheManager with mocked dependencies"""
        # For initialization tests, we need to patch the dependencies import
        # But for other tests, we can use the fixture with pre-injected service
        return PDFImageCacheManager(cache_service=mock_cache_service)

    @pytest.mark.asyncio
    async def test_get_cached_images_success(self, cache_manager, mock_cache_service, sample_pdf_path):
        """Test successful retrieval of cached images"""
        # Arrange
        expected_images = ["image1.png", "image2.png", "image3.png"]
        mock_cache_service.get_cached_images.return_value = expected_images

        # Act
        result = await cache_manager.get_cached_images(sample_pdf_path)

        # Assert
        assert result == expected_images
        mock_cache_service.get_cached_images.assert_called_once_with(sample_pdf_path)

    @pytest.mark.asyncio
    async def test_get_cached_images_cache_hit(self, cache_manager, mock_cache_service, sample_pdf_path,
                                               mock_dependencies):
        """Test cache hit scenario"""
        # Arrange
        cached_images = ["cached1.png", "cached2.png"]
        mock_cache_service.get_cached_images.return_value = cached_images

        # Act
        result = await cache_manager.get_cached_images(sample_pdf_path)

        # Assert
        assert result == cached_images
        mock_dependencies['logger'].debug.assert_any_call(f"Cache hit for PDF: {sample_pdf_path}")

    @pytest.mark.asyncio
    async def test_get_cached_images_cache_miss(self, cache_manager, mock_cache_service, sample_pdf_path,
                                                mock_dependencies):
        """Test cache miss scenario"""
        # Arrange
        mock_cache_service.get_cached_images.return_value = None

        # Act
        result = await cache_manager.get_cached_images(sample_pdf_path)

        # Assert
        assert result is None
        mock_dependencies['logger'].debug.assert_any_call(f"Cache miss for PDF: {sample_pdf_path}")

    @pytest.mark.asyncio
    async def test_get_cached_images_cache_disabled(self, cache_manager, mock_cache_service, sample_pdf_path,
                                                    mock_dependencies):
        """Test when caching is globally disabled"""
        # Arrange
        mock_cache_service._global_cache_disabled = True

        # Act
        result = await cache_manager.get_cached_images(sample_pdf_path)

        # Assert
        assert result is None
        mock_cache_service.get_cached_images.assert_not_called()
        mock_dependencies['logger'].debug.assert_called_with(
            f"Caching disabled, skipping get_cached_images for: {sample_pdf_path}"
        )

    @pytest.mark.asyncio
    async def test_get_cached_images_service_error(self, cache_manager, mock_cache_service, sample_pdf_path,
                                                   mock_dependencies):
        """Test when cache service raises an exception"""
        # Arrange
        mock_cache_service.get_cached_images.side_effect = Exception("Cache service error")

        # Act
        result = await cache_manager.get_cached_images(sample_pdf_path)

        # Assert
        assert result is None
        mock_dependencies['logger'].error.assert_called_once()
        error_call = mock_dependencies['logger'].error.call_args[0][0]
        assert f"Failed to get cached images for {sample_pdf_path}" in error_call


class TestCacheImages:
    """Test cache_images method"""

    @pytest.mark.asyncio
    async def test_cache_images_success(self, cache_manager, mock_cache_service,
                                        sample_pdf_path, sample_image_paths, mock_dependencies):
        """Test successful image caching"""
        # Arrange
        mock_cache_service.cache_images.return_value = True
        ttl_days = 7

        # Act
        result = await cache_manager.cache_images(sample_pdf_path, sample_image_paths, ttl_days)

        # Assert
        assert result is True
        mock_cache_service.cache_images.assert_called_once_with(
            pdf_path=sample_pdf_path,
            image_paths=sample_image_paths,
            ttl_days=ttl_days
        )
        mock_dependencies['logger'].info.assert_called_with(
            f"Cached {len(sample_image_paths)} images for PDF: {sample_pdf_path} (TTL: {ttl_days} days)"
        )

    @pytest.mark.asyncio
    async def test_cache_images_failure(self, cache_manager, mock_cache_service,
                                        sample_pdf_path, sample_image_paths, mock_dependencies):
        """Test when caching fails"""
        # Arrange
        mock_cache_service.cache_images.return_value = False

        # Act
        result = await cache_manager.cache_images(sample_pdf_path, sample_image_paths)

        # Assert
        assert result is False
        mock_dependencies['logger'].warning.assert_called_with(
            f"Failed to cache images for PDF: {sample_pdf_path}"
        )

    @pytest.mark.asyncio
    async def test_cache_images_cache_disabled(self, cache_manager, mock_cache_service,
                                               sample_pdf_path, sample_image_paths, mock_dependencies):
        """Test caching when cache is globally disabled"""
        # Arrange
        mock_cache_service._global_cache_disabled = True

        # Act
        result = await cache_manager.cache_images(sample_pdf_path, sample_image_paths)

        # Assert
        assert result is False
        mock_cache_service.cache_images.assert_not_called()
        mock_dependencies['logger'].debug.assert_called_with(
            f"Caching disabled, skipping cache_images for: {sample_pdf_path}"
        )

    @pytest.mark.asyncio
    async def test_cache_images_empty_list(self, cache_manager, mock_cache_service,
                                           sample_pdf_path, mock_dependencies):
        """Test caching with empty image list"""
        # Arrange
        empty_image_paths = []
        mock_cache_service.cache_images.return_value = True

        # Act
        result = await cache_manager.cache_images(sample_pdf_path, empty_image_paths)

        # Assert
        assert result is True
        mock_cache_service.cache_images.assert_called_once_with(
            pdf_path=sample_pdf_path,
            image_paths=empty_image_paths,
            ttl_days=7  # Default TTL
        )

    @pytest.mark.asyncio
    async def test_cache_images_service_error(self, cache_manager, mock_cache_service,
                                              sample_pdf_path, sample_image_paths, mock_dependencies):
        """Test when cache service raises exception"""
        # Arrange
        mock_cache_service.cache_images.side_effect = Exception("Cache storage error")

        # Act
        result = await cache_manager.cache_images(sample_pdf_path, sample_image_paths)

        # Assert
        assert result is False
        mock_dependencies['logger'].error.assert_called_once()
        error_call = mock_dependencies['logger'].error.call_args[0][0]
        assert f"Failed to cache images for {sample_pdf_path}" in error_call

    @pytest.mark.asyncio
    async def test_cache_images_custom_ttl(self, cache_manager, mock_cache_service,
                                           sample_pdf_path, sample_image_paths):
        """Test caching with custom TTL values"""
        test_cases = [
            (1, 1),  # 1 day
            (7, 7),  # 1 week (default)
            (30, 30),  # 1 month
            (365, 365)  # 1 year
        ]

        for ttl_days, expected_ttl in test_cases:
            mock_cache_service.cache_images.reset_mock()
            mock_cache_service.cache_images.return_value = True

            result = await cache_manager.cache_images(sample_pdf_path, sample_image_paths, ttl_days)

            assert result is True
            mock_cache_service.cache_images.assert_called_once_with(
                pdf_path=sample_pdf_path,
                image_paths=sample_image_paths,
                ttl_days=expected_ttl
            )


class TestDeleteCachedImages:
    """Test delete_cached_images method"""

    @pytest.mark.asyncio
    async def test_delete_cached_images_success(self, cache_manager, mock_cache_service,
                                                sample_pdf_path, mock_dependencies):
        """Test successful deletion of cached images"""
        # Arrange
        mock_cache_service.delete_cached_images.return_value = True

        # Act
        result = await cache_manager.delete_cached_images(sample_pdf_path)

        # Assert
        assert result is True
        mock_cache_service.delete_cached_images.assert_called_once_with(sample_pdf_path)
        mock_dependencies['logger'].info.assert_called_with(
            f"Deleted cached images for PDF: {sample_pdf_path}"
        )

    @pytest.mark.asyncio
    async def test_delete_cached_images_not_found(self, cache_manager, mock_cache_service,
                                                  sample_pdf_path, mock_dependencies):
        """Test deletion when images not found in cache"""
        # Arrange
        mock_cache_service.delete_cached_images.return_value = False

        # Act
        result = await cache_manager.delete_cached_images(sample_pdf_path)

        # Assert
        assert result is False
        mock_dependencies['logger'].debug.assert_called_with(
            f"No cached images found for PDF: {sample_pdf_path}"
        )

    @pytest.mark.asyncio
    async def test_delete_cached_images_cache_disabled(self, cache_manager, mock_cache_service,
                                                       sample_pdf_path, mock_dependencies):
        """Test deletion when cache is globally disabled"""
        # Arrange
        mock_cache_service._global_cache_disabled = True

        # Act
        result = await cache_manager.delete_cached_images(sample_pdf_path)

        # Assert
        assert result is False
        mock_cache_service.delete_cached_images.assert_not_called()
        mock_dependencies['logger'].debug.assert_called_with(
            f"Caching disabled, skipping delete_cached_images for: {sample_pdf_path}"
        )

    @pytest.mark.asyncio
    async def test_delete_cached_images_service_error(self, cache_manager, mock_cache_service,
                                                      sample_pdf_path, mock_dependencies):
        """Test when deletion raises exception"""
        # Arrange
        mock_cache_service.delete_cached_images.side_effect = Exception("Deletion error")

        # Act
        result = await cache_manager.delete_cached_images(sample_pdf_path)

        # Assert
        assert result is False
        mock_dependencies['logger'].error.assert_called_once()
        error_call = mock_dependencies['logger'].error.call_args[0][0]
        assert f"Failed to delete cached images for {sample_pdf_path}" in error_call


class TestClearAllPDFImages:
    """Test clear_all_pdf_images method"""

    @pytest.mark.asyncio
    async def test_clear_all_pdf_images_success(self, cache_manager, mock_cache_service, mock_dependencies):
        """Test successful clearing of all PDF images"""
        # Arrange
        expected_cleared_count = 42
        mock_cache_service.clear_namespace.return_value = expected_cleared_count

        # Act
        result = await cache_manager.clear_all_pdf_images()

        # Assert
        assert result == expected_cleared_count
        mock_cache_service.clear_namespace.assert_called_once_with("pdf_images")
        mock_dependencies['logger'].info.assert_called_with(
            f"Cleared all PDF image cache entries: {expected_cleared_count} entries"
        )

    @pytest.mark.asyncio
    async def test_clear_all_pdf_images_cache_disabled(self, cache_manager, mock_cache_service, mock_dependencies):
        """Test clearing when cache is globally disabled"""
        # Arrange
        mock_cache_service._global_cache_disabled = True

        # Act
        result = await cache_manager.clear_all_pdf_images()

        # Assert
        assert result == 0
        mock_cache_service.clear_namespace.assert_not_called()
        mock_dependencies['logger'].debug.assert_called_with(
            "Caching disabled, skipping clear_all_pdf_images"
        )

    @pytest.mark.asyncio
    async def test_clear_all_pdf_images_service_error(self, cache_manager, mock_cache_service, mock_dependencies):
        """Test when clearing raises exception"""
        # Arrange
        mock_cache_service.clear_namespace.side_effect = Exception("Clear error")

        # Act
        result = await cache_manager.clear_all_pdf_images()

        # Assert
        assert result == 0
        mock_dependencies['logger'].error.assert_called_once()
        error_call = mock_dependencies['logger'].error.call_args[0][0]
        assert "Failed to clear PDF image cache" in error_call

    @pytest.mark.asyncio
    async def test_clear_all_pdf_images_zero_count(self, cache_manager, mock_cache_service, mock_dependencies):
        """Test clearing when no entries exist"""
        # Arrange
        mock_cache_service.clear_namespace.return_value = 0

        # Act
        result = await cache_manager.clear_all_pdf_images()

        # Assert
        assert result == 0
        mock_dependencies['logger'].info.assert_called_with(
            "Cleared all PDF image cache entries: 0 entries"
        )


class TestGetCacheStats:
    """Test get_cache_stats method"""

    @pytest.mark.asyncio
    async def test_get_cache_stats_success(self, cache_manager, mock_cache_service):
        """Test successful retrieval of cache statistics"""
        # Arrange
        expected_stats = {
            "total_entries": 100,
            "namespace_size_bytes": 1024000,
            "oldest_entry": "2024-01-01T00:00:00",
            "newest_entry": "2024-01-10T00:00:00"
        }
        mock_cache_service.get_namespace_stats.return_value = expected_stats

        # Act
        result = await cache_manager.get_cache_stats()

        # Assert
        assert result["total_entries"] == 100
        assert result["namespace_size_bytes"] == 1024000
        assert result["manager"] == "PDFImageCacheManager"
        assert result["global_cache_enabled"] is True
        mock_cache_service.get_namespace_stats.assert_called_once_with("pdf_images")

    @pytest.mark.asyncio
    async def test_get_cache_stats_cache_disabled(self, cache_manager, mock_cache_service):
        """Test stats retrieval when cache is disabled"""
        # Arrange
        mock_cache_service._global_cache_disabled = True
        mock_cache_service.get_namespace_stats.return_value = {"total_entries": 0}

        # Act
        result = await cache_manager.get_cache_stats()

        # Assert
        assert result["global_cache_enabled"] is False

    @pytest.mark.asyncio
    async def test_get_cache_stats_service_error(self, cache_manager, mock_cache_service, mock_dependencies):
        """Test when stats retrieval raises exception"""
        # Arrange
        mock_cache_service.get_namespace_stats.side_effect = Exception("Stats error")

        # Act
        result = await cache_manager.get_cache_stats()

        # Assert
        assert result["status"] == "error"
        assert result["namespace"] == "pdf_images"
        assert result["manager"] == "PDFImageCacheManager"
        assert "error" in result
        mock_dependencies['logger'].error.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_cache_stats_empty_cache(self, cache_manager, mock_cache_service):
        """Test stats for empty cache"""
        # Arrange
        mock_cache_service.get_namespace_stats.return_value = {}

        # Act
        result = await cache_manager.get_cache_stats()

        # Assert
        assert result["manager"] == "PDFImageCacheManager"
        assert result["global_cache_enabled"] is True


class TestConcurrentOperations:
    """Test concurrent/parallel operations"""

    @pytest.mark.asyncio
    async def test_concurrent_get_operations(self, cache_manager, mock_cache_service):
        """Test multiple concurrent get operations"""
        # Arrange
        pdf_paths = ["doc1.pdf", "doc2.pdf", "doc3.pdf"]
        expected_results = {
            "doc1.pdf": ["img1.png"],
            "doc2.pdf": ["img2.png", "img3.png"],
            "doc3.pdf": None
        }

        def side_effect(pdf_path):
            return expected_results.get(pdf_path)

        mock_cache_service.get_cached_images.side_effect = side_effect

        # Act - Run concurrently
        tasks = [
            cache_manager.get_cached_images(pdf_path)
            for pdf_path in pdf_paths
        ]
        results = await asyncio.gather(*tasks)

        # Assert
        assert len(results) == 3
        assert results[0] == ["img1.png"]
        assert results[1] == ["img2.png", "img3.png"]
        assert results[2] is None
        assert mock_cache_service.get_cached_images.call_count == 3

    @pytest.mark.asyncio
    async def test_concurrent_cache_operations(self, cache_manager, mock_cache_service):
        """Test multiple concurrent cache operations"""
        # Arrange
        operations = [
            ("cache", "doc1.pdf", ["img1.png"]),
            ("get", "doc2.pdf", None),
            ("delete", "doc3.pdf", True),
            ("cache", "doc4.pdf", ["img4.png", "img5.png"])
        ]

        mock_cache_service.cache_images.return_value = True
        mock_cache_service.get_cached_images.return_value = None
        mock_cache_service.delete_cached_images.return_value = True

        # Act - Run operations concurrently
        async def run_operation(op_type, pdf_path, images):
            if op_type == "cache":
                return await cache_manager.cache_images(pdf_path, images)
            elif op_type == "get":
                return await cache_manager.get_cached_images(pdf_path)
            elif op_type == "delete":
                return await cache_manager.delete_cached_images(pdf_path)

        tasks = [
            run_operation(op_type, pdf_path, images)
            for op_type, pdf_path, images in operations
        ]

        results = await asyncio.gather(*tasks)

        # Assert - Allow None results (get operation returns None)
        assert len(results) == 4
        # The get operation returns None, so we can't assert all are not None
        # Instead, check that we got the expected number of results
        assert results.count(True) == 3  # Three operations return True
        assert results.count(None) == 1  # One operation (get) returns None


class TestEdgeCases:
    """Test edge cases and error conditions"""

    @pytest.mark.asyncio
    async def test_none_pdf_path(self, cache_manager, mock_cache_service):
        """Test with None PDF path"""
        # Act
        result = await cache_manager.get_cached_images(None)

        # Assert - Should not raise TypeError, but may return None or propagate error
        # The cache service will receive None and handle it
        mock_cache_service.get_cached_images.assert_called_once_with(None)
        # Result depends on mock behavior

    @pytest.mark.asyncio
    async def test_empty_pdf_path(self, cache_manager, mock_cache_service):
        """Test with empty PDF path"""
        # Act
        result = await cache_manager.get_cached_images("")

        # Assert
        mock_cache_service.get_cached_images.assert_called_once_with("")
        # Don't assert result value as it depends on mock

    @pytest.mark.asyncio
    async def test_none_pdf_path(self, cache_manager, mock_cache_service):
        """Test with None PDF path - passes None to service"""
        # Arrange
        mock_cache_service.get_cached_images.return_value = None

        # Act
        result = await cache_manager.get_cached_images(None)

        # Assert
        assert result is None
        mock_cache_service.get_cached_images.assert_called_once_with(None)


    @pytest.mark.asyncio
    async def test_large_number_of_images(self, cache_manager, mock_cache_service, sample_pdf_path):
        """Test caching with large number of images"""
        # Arrange
        large_image_list = [f"image_{i}.png" for i in range(1000)]
        mock_cache_service.cache_images.return_value = True

        # Act
        result = await cache_manager.cache_images(sample_pdf_path, large_image_list)

        # Assert
        assert result is True
        mock_cache_service.cache_images.assert_called_once()
        called_args = mock_cache_service.cache_images.call_args[1]
        assert len(called_args['image_paths']) == 1000

    @pytest.mark.asyncio
    async def test_very_long_pdf_path(self, cache_manager, mock_cache_service):
        """Test with very long PDF path"""
        # Arrange
        long_path = "/" + "a" * 500 + "/document.pdf"
        mock_cache_service.get_cached_images.return_value = ["image.png"]

        # Act
        result = await cache_manager.get_cached_images(long_path)

        # Assert
        assert result == ["image.png"]
        mock_cache_service.get_cached_images.assert_called_once_with(long_path)

    @pytest.mark.asyncio
    async def test_special_characters_in_path(self, cache_manager, mock_cache_service):
        """Test with special characters in PDF path"""
        # Arrange
        special_path = "/path/with spaces/and-special!@#$%^&*().pdf"
        mock_cache_service.get_cached_images.return_value = ["image.png"]

        # Act
        result = await cache_manager.get_cached_images(special_path)

        # Assert
        assert result == ["image.png"]
        mock_cache_service.get_cached_images.assert_called_once_with(special_path)


# ============================================================================
# PERFORMANCE TESTS
# ============================================================================

class TestPerformance:
    """Performance-related tests"""

    @pytest.mark.asyncio
    @pytest.mark.timeout(5)  # 5 second timeout
    async def test_get_cached_images_performance(self, cache_manager, mock_cache_service):
        """Test get_cached_images performance with many calls"""
        # Arrange
        mock_cache_service.get_cached_images.return_value = ["image.png"]

        # Act - Make many calls
        for i in range(100):
            await cache_manager.get_cached_images(f"doc_{i}.pdf")

        # Assert - Should complete within timeout
        assert mock_cache_service.get_cached_images.call_count == 100

    @pytest.mark.asyncio
    async def test_initialization_performance(self):
        """Test initialization performance"""
        import time

        # Arrange
        mock_service = AsyncMock()

        # Act
        start_time = time.time()
        manager = PDFImageCacheManager(cache_service=mock_service)
        await manager._ensure_initialized()
        end_time = time.time()

        # Assert - Should initialize quickly
        assert (end_time - start_time) < 1.0  # Less than 1 second

# ============================================================================
# MAIN TEST RUNNER
# ============================================================================

if __name__ == "__main__":
    # Run tests
    import sys

    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))