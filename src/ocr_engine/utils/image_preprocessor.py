# Add this import at the top of the file with other imports
from pathlib import Path

import logging
from PIL import Image, ImageEnhance, ImageFilter
import numpy as np

logger = logging.getLogger(__name__)

# Future Enhancements
# Additional production enhancements:
# - Deskew detection/correction
# - Noise removal (salt & pepper)
# - Border removal
# - Table structure enhancement
# - Binarization with adaptive thresholding

# Add this class in the utils module or directly in ocr_engine.py
class ImagePreprocessor:
    """Minimal image preprocessing optimized for UK VAT invoices (MVP version)."""

    @staticmethod
    def preprocess(image_path: Path) -> Image.Image:
        """
        Apply minimal preprocessing specifically for UK VAT invoices.
        Focuses on improving OCR accuracy for printed text in invoices.

        UK VAT invoices typically have:
        - Black text on white background
        - Printed (not handwritten) text
        - Structured tables and boxes
        - Company logos and branding colors

        Returns: Preprocessed PIL Image
        """
        try:
            # 1. Open image (basic loading - already in safe_load_image)
            img = Image.open(image_path)

            # 2. Convert to grayscale if color (most UK invoices are black/white or can be)
            if img.mode != 'L':
                img = img.convert('L')  # Grayscale
                # UK VAT invoices often use color for logos, but text extraction
                # is better with grayscale for OCR

            # 3. Slight sharpening for printed text clarity
            # UK VAT invoices have printed text that benefits from sharpening
            img = img.filter(ImageFilter.SHARPEN)

            # 4. Minor contrast enhancement
            # UK invoices often have poor scan quality
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(1.2)  # 20% more contrast

            # 5. Minor brightness adjustment
            enhancer = ImageEnhance.Brightness(img)
            img = enhancer.enhance(1.1)  # 10% brighter

            # 6. Resize if image is too large (UK invoices are usually A4)
            # Tesseract works best with 300 DPI images
            max_dimension = 3500  # pixels
            if max(img.size) > max_dimension:
                ratio = max_dimension / max(img.size)
                new_size = tuple(int(dim * ratio) for dim in img.size)
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            return img

        except Exception as e:
            logger.warning(f"Preprocessing failed for {image_path.name}: {e}")
            # Fall back to original image loading
            return Image.open(image_path)


