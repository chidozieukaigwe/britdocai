import logging
import re
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)


class FilePathSanitizer:
    """Sanitize and validate file paths for security"""

    ALLOWED_FILENAME_CHARS = r"^[a-zA-Z0-9\-_\.\s\(\)\[\]]+$"

    # Updated: More specific blacklist patterns
    # Don't blacklist all forward slashes, only suspicious patterns
    # Updated: Remove r'^/' from blacklist since /tmp is allowed
    BLACKLISTED_PATTERNS = [
        r"\.\./",  # Directory traversal up
        r"\.\.\\",  # Directory traversal up (Windows)
        r"^[A-Za-z]:\\",  # Absolute path (Windows) - C:\ etc.
        r"\|\|",  # Command separator
        r"&&",  # Command separator
        r";",  # Command separator
        r"`",  # Command substitution
        r"\$\(",  # Command substitution
        r"<",  # Redirection
        r">",  # Redirection
        r"\|",  # Pipe
        r"\*",  # Wildcard (in path context)
        r"\?",  # Wildcard
        r"\[",  # Character class (could be wildcard)
        r"\]",  # Character class
    ]

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        from ocr_engine.config.dependencies import get_pdf_processing_service

        if not filename:
            return "unknown.pdf"

        pdf_processor_service = get_pdf_processing_service()

        return pdf_processor_service.sanitize_filename(filename)

    @staticmethod
    def validate_file_path(file_path: Union[str, Path]) -> bool:
        try:
            path = Path(file_path).resolve()
            path_str = str(path)

            # Check for blacklisted patterns
            for pattern in FilePathSanitizer.BLACKLISTED_PATTERNS:
                if re.search(pattern, path_str, re.IGNORECASE):
                    logger.warning(
                        f"Blacklisted pattern in path: {pattern} in {path_str}"
                    )
                    return False

            # Ensure path is within temp directory
            temp_dir = Path(tempfile.gettempdir()).resolve()
            if not path_str.startswith(str(temp_dir)):
                logger.warning(
                    f"Path outside temp directory: {path} (temp dir is {temp_dir})"
                )
                return False

            return True
        except Exception as e:
            logger.error(f"Path validation error: {e}")
            return False

    @staticmethod
    def create_secure_temp_path(original_filename: str) -> Path:
        sanitized_name = FilePathSanitizer.sanitize_filename(original_filename)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = str(uuid.uuid4())[:8]
        safe_filename = f"{timestamp}_{unique_id}_{sanitized_name}"

        temp_dir = Path(tempfile.gettempdir()) / "ocr_uploads"
        temp_dir.mkdir(exist_ok=True, mode=0o700)

        return temp_dir / safe_filename
