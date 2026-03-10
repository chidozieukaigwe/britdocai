from abc import ABC, abstractmethod
from typing import Generator, Optional, Tuple


class IPDFConverter(ABC):
    """Interface for PDF to image conversion"""

    @abstractmethod
    def convert_to_images(
        self,
        pdf_path: str,
        dpi: int = 300,
        output_folder: Optional[str] = None,
        file_format: str = "jpg",
        quality: int = 95,
    ) -> Generator[Tuple[int, any, any], None, None]:
        pass

    @abstractmethod
    def cleanup_temp_files(self, output_folder: str):
        pass
