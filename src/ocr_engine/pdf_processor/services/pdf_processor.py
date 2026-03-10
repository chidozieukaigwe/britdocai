import logging
import os
from typing import Generator, List, Optional, Tuple

import cv2

from ocr_engine.pdf_processor.services.pdf_converter import PDFConverter

logger = logging.getLogger("ocr_engine.pdf_processor.services.pdf_processor")


class PDFProcessor:
    """
    Coordinates the PDF processing workflow using specialized services
    """

    def __init__(
        self,
        pdf_path: str,
        output_folder: Optional[str] = None,
        dpi: int = 300,
        file_format: str = "jpg",
        quality: int = 95,
        remove_temp_files: bool = True,
    ):
        self.pdf_path = pdf_path
        self.dpi = dpi
        self.file_format = file_format
        self.quality = quality
        self.remove_temp_files = remove_temp_files
        self.converted_image_paths = []
        self.pagesCount = 0

        # Initialize specialized services
        self.pdf_converter = PDFConverter()
        from ocr_engine.pdf_processor.cache.pdf_image_cache_manager import (
            PDFImageCacheManager,
        )

        self.cache_manager = PDFImageCacheManager()

        # Setup output directory - use path manager
        self.output_folder = self._resolve_output_folder(output_folder)

    def _resolve_output_folder(self, output_folder: Optional[str]) -> Optional[str]:
        """Resolve output folder with proper fallback"""

        if output_folder is not None:
            return output_folder
        else:
            return None  # Explicitly return None if no default available

    def process_to_images(self) -> Generator[Tuple[int, any], None, None]:
        """
        Memory-efficient generator that yields OpenCV images one page at a time
        """

        for page_num, opencv_image, pil_image in self.pdf_converter.convert_to_images(
            pdf_path=self.pdf_path,
            dpi=self.dpi,
            output_folder=self.output_folder,
            file_format=self.file_format,
            quality=self.quality,
        ):
            try:
                # Only to save to disk and record paths if output folder is specified
                if self.output_folder and self.output_folder != "None":
                    output_path = os.path.join(
                        self.output_folder, f"page_{page_num:04d}.{self.file_format}"
                    )

                    if self.file_format.lower() in ("jpg", "jpeg"):
                        cv2.imwrite(
                            output_path,
                            opencv_image,
                            [cv2.IMWRITE_JPEG_QUALITY, self.quality],
                        )

                    elif self.file_format.lower() == "png":
                        cv2.imwrite(
                            output_path,
                            opencv_image,
                            [cv2.IMWRITE_PNG_COMPRESSION, self.quality // 10],
                        )
                    else:
                        cv2.imwrite(output_path, opencv_image)

                    # Only add to converted_image_paths if we actually saved to disk
                    self.converted_image_paths.append(output_path)
                    self.pagesCount += 1

                else:
                    # When no output folder, we still process the page but dont save to disk
                    self.pagesCount += 1  # Still count the page for tracking
                    image_conversion_completed = True

                yield page_num, opencv_image

            except Exception as e:
                print(f"Unexpected error during conversion: {page_num}: {str(e)}")
                raise
            finally:
                if self.remove_temp_files:
                    self.pdf_converter.cleanup_temp_files(self.output_folder)

    async def execute_processing_pipeline(self) -> List[str]:
        """Executes the complete PDF processing pipeline with caching"""

        # checked cache first
        cached_images = await self.cache_manager.get_cached_images(self.pdf_path)

        if cached_images:
            print("Cache hit: Returning pre-converted images")
            return cached_images
        else:
            for page_num, cv_image in self.process_to_images():
                print(f"Processing page {page_num}:(shape: {cv_image.shape})")

                # example processing - find edges (can be extracted to another service)
                gray = cv2.cvtColor(cv_image, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(gray, 100, 200)

                # memory management
                del cv_image
                del gray
                del edges

            print("Creating cached images....")

            await self.cache_manager.cache_images(
                pdf_path=self.pdf_path, image_paths=self.converted_image_paths
            )

            return self.converted_image_paths

    def get_converted_image_paths(self) -> List[str]:
        """
        Returns the converted image paths
        """
        return self.converted_image_paths
