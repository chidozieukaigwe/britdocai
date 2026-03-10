# pdf_image_cache_manager.py - Updated
import logging
from typing import List, Optional

logger = logging.getLogger("ocr_engine.pdf_processor.cache.pdf_image_cache_manager")


class PDFImageCacheManager:
    """Handles caching of PDF images using CacheService"""

    def __init__(self, cache_service=None):
        """
        Initialize PDF image cache manager.

        Args:
            cache_service: Optional CacheService instance. If not provided,
                          will be obtained from dependencies when needed.
        """
        self.cache_service = cache_service
        self._initialized = False

    async def _ensure_initialized(self):
        """Ensure cache service is initialized"""
        if not self._initialized:
            if self.cache_service is None:
                # Import here to avoid circular imports
                from ocr_engine.config.dependencies import get_cache_service

                self.cache_service = await get_cache_service()

            if self.cache_service is None:
                raise RuntimeError("Cache service not available")

            self._initialized = True

    async def get_cached_images(self, pdf_path: str) -> Optional[List[str]]:
        """
        Get cached images for a PDF file.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            List of image paths if cached, None otherwise
        """
        try:
            await self._ensure_initialized()

            if self.cache_service._global_cache_disabled:
                logger.debug(
                    f"Caching disabled, skipping get_cached_images for: {pdf_path}"
                )
                return None

            cached_images = await self.cache_service.get_cached_images(pdf_path)

            if cached_images:
                logger.debug(f"Cache hit for PDF: {pdf_path}")
                return cached_images
            else:
                logger.debug(f"Cache miss for PDF: {pdf_path}")
                return None

        except Exception as e:
            logger.error(f"Failed to get cached images for {pdf_path}: {e}")
            return None

    async def cache_images(
        self, pdf_path: str, image_paths: List[str], ttl_days: int = 7
    ) -> bool:
        """
        Cache images for a PDF file.

        Args:
            pdf_path: Path to the PDF file
            image_paths: List of image file paths
            ttl_days: Time to live in days (default: 7)

        Returns:
            True if caching succeeded, False otherwise
        """
        try:
            await self._ensure_initialized()

            if self.cache_service._global_cache_disabled:
                logger.debug(f"Caching disabled, skipping cache_images for: {pdf_path}")
                return False

            success = await self.cache_service.cache_images(
                pdf_path=pdf_path, image_paths=image_paths, ttl_days=ttl_days
            )

            if success:
                logger.info(
                    f"Cached {len(image_paths)} images for PDF: {pdf_path} (TTL: {ttl_days} days)"
                )
            else:
                logger.warning(f"Failed to cache images for PDF: {pdf_path}")

            return success

        except Exception as e:
            logger.error(f"Failed to cache images for {pdf_path}: {e}")
            return False

    async def delete_cached_images(self, pdf_path: str) -> bool:
        """
        Delete cached images for a PDF file.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            True if deletion succeeded, False otherwise
        """
        try:
            await self._ensure_initialized()

            if self.cache_service._global_cache_disabled:
                logger.debug(
                    f"Caching disabled, skipping delete_cached_images for: {pdf_path}"
                )
                return False

            success = await self.cache_service.delete_cached_images(pdf_path)

            if success:
                logger.info(f"Deleted cached images for PDF: {pdf_path}")
            else:
                logger.debug(f"No cached images found for PDF: {pdf_path}")

            return success

        except Exception as e:
            logger.error(f"Failed to delete cached images for {pdf_path}: {e}")
            return False

    async def clear_all_pdf_images(self) -> int:
        """
        Clear all cached PDF images.

        Returns:
            Number of cache entries cleared
        """
        try:
            await self._ensure_initialized()

            if self.cache_service._global_cache_disabled:
                logger.debug("Caching disabled, skipping clear_all_pdf_images")
                return 0

            cleared_count = await self.cache_service.clear_namespace("pdf_images")
            logger.info(f"Cleared all PDF image cache entries: {cleared_count} entries")
            return cleared_count

        except Exception as e:
            logger.error(f"Failed to clear PDF image cache: {e}")
            return 0

    async def get_cache_stats(self) -> dict:
        """
        Get PDF image cache statistics.

        Returns:
            Dictionary with cache statistics
        """
        try:
            await self._ensure_initialized()

            stats = await self.cache_service.get_namespace_stats("pdf_images")
            stats["manager"] = "PDFImageCacheManager"
            stats[
                "global_cache_enabled"
            ] = not self.cache_service._global_cache_disabled

            return stats

        except Exception as e:
            logger.error(f"Failed to get PDF image cache stats: {e}")
            return {
                "status": "error",
                "namespace": "pdf_images",
                "error": str(e),
                "manager": "PDFImageCacheManager",
            }

    @classmethod
    async def create(cls) -> "PDFImageCacheManager":
        """
        Factory method to create a PDFImageCacheManager with initialized dependencies.

        Returns:
            Initialized PDFImageCacheManager instance
        """
        try:
            from ocr_engine.config.dependencies import get_cache_service

            cache_service = await get_cache_service()

            manager = cls(cache_service=cache_service)
            await manager._ensure_initialized()  # Ensure it's fully initialized

            return manager

        except Exception as e:
            logger.error(f"Failed to create PDFImageCacheManager: {e}")
            # Return uninitialized instance that will initialize on first use
            return cls()
