import os
from typing import Generator, Optional, Tuple

import cv2
import numpy as np
from pdf2image import convert_from_path

from ocr_engine.pdf_processor.contracts.ipdf_converter import IPDFConverter


class PDFConverter(IPDFConverter):
    """Handles PDF to image conversion"""

    def convert_to_images(
        self,
        pdf_path: str,
        dpi: int = 300,
        output_folder: Optional[str] = None,
        file_format: str = "jpg",
        quality: int = 95,
    ) -> Generator[Tuple[int, any, any], None, None]:
        for page_num, pil_image in enumerate(
            convert_from_path(
                pdf_path=pdf_path,
                dpi=dpi,
                output_folder=output_folder,
                first_page=1,
                last_page=None,
            ),
            start=1,
        ):
            try:
                numpy_image = np.array(pil_image)
                opencv_image = cv2.cvtColor(numpy_image, cv2.COLOR_RGB2BGR)

                yield page_num, opencv_image, pil_image

                # explicit cleanup
                del pil_image
                del numpy_image

            except Exception as e:
                print(f"Error processing page {page_num}: {str(e)}")
                raise

    def cleanup_temp_files(self, output_folder: str):
        """Remove temporary PPM files from output directory"""
        try:
            # Check if directory exists
            if not os.path.exists(output_folder):
                print(f"Output folder does not exist: {output_folder}")
                return

            for filename in os.listdir(output_folder):
                if filename.lower().endswith(".ppm"):
                    try:
                        os.remove(os.path.join(output_folder, filename))
                    except Exception as e:
                        print(f"Error cleaning temp file: {filename}: {str(e)}")
        except Exception as e:
            print(f"Error accessing output folder {output_folder}: {str(e)}")
