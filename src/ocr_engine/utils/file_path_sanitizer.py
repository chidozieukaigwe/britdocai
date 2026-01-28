from pathlib import Path
from typing import Union


class FilePathSanitizer:
    """Sanitize and validate file paths for security"""

    ALLOWED_FILENAME_CHARS = r'^[a-zA-Z0-9\-_\.\s\(\)\[\]]+$'
    BLACKLISTED_PATTERNS = [
        r'\.\./', r'\.\.\\', r'/', r'\\', r':',
        r'\|\|', r'&&', r';', r'`', r'\$\(',
    ]

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        if not filename:
            return "unknown.pdf"

        filename = filename.replace('\0', '')
        sanitized = re.sub(r'[^\w\-_. ()\[\]]', '_', filename)

        if not sanitized.lower().endswith('.pdf'):
            sanitized = sanitized + '.pdf'

        return sanitized[:255]

    @staticmethod
    def validate_file_path(file_path: Union[str, Path]) -> bool:
        try:
            path = Path(file_path).resolve()
            path_str = str(path)

            for pattern in FilePathSanitizer.BLACKLISTED_PATTERNS:
                if re.search(pattern, path_str, re.IGNORECASE):
                    logger.warning(f"Blacklisted pattern in path: {pattern}")
                    return False

            temp_dir = Path("/tmp").resolve()
            if not str(path).startswith(str(temp_dir)):
                logger.warning(f"Path outside temp directory: {path}")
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