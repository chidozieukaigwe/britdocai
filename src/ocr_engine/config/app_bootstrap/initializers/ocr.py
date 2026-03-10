# bootstrap/initializers/ocr.py
import logging
import os
import platform
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from ocr_engine.config.app_bootstrap.base import ComponentInitializer

logger = logging.getLogger(__name__)


class OCRInitializer(ComponentInitializer):
    """OCR/Tesseract initializer"""

    async def initialize(self) -> Dict[str, Any]:
        """Initialize OCR system"""
        try:
            logger.info("Initializing OCR system")

            # Check Tesseract installation
            tesseract_installed = await self._check_tesseract_installation()

            if not tesseract_installed:
                logger.warning("Tesseract not found, attempting installation...")
                installed = await self._install_tesseract()
                if not installed:
                    return {
                        "success": False,
                        "message": "Tesseract installation required",
                        "error": "Tesseract not installed",
                    }

            # Get Tesseract version
            version = await self._get_tesseract_version()

            # Setup language files
            tessdata_dir = await self._setup_language_files()

            # Set environment variable
            if tessdata_dir:
                os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)

            self.initialized = True
            logger.info(f"OCR system initialized with Tesseract {version}")

            return {
                "success": True,
                "message": "OCR system initialized",
                "tesseract_version": version,
                "tessdata_dir": str(tessdata_dir) if tessdata_dir else "N/A",
                "languages": self.config.tesseract_languages,
                "timeout": self.config.tesseract_timeout,
            }

        except Exception as e:
            logger.error(f"Failed to initialize OCR system: {str(e)}")
            return {
                "success": False,
                "message": f"OCR initialization failed: {str(e)}",
                "error": str(e),
            }

    async def _check_tesseract_installation(self) -> bool:
        """Check if Tesseract is installed"""
        try:
            result = subprocess.run(
                ["tesseract", "--version"], capture_output=True, text=True, timeout=5
            )
            return result.returncode == 0
        except (subprocess.SubprocessError, FileNotFoundError):
            return False

    async def _get_tesseract_version(self) -> str:
        """Get Tesseract version"""
        try:
            result = subprocess.run(
                ["tesseract", "--version"], capture_output=True, text=True, timeout=5
            )
            # Extract version from output
            for line in result.stdout.split("\n"):
                if line.startswith("tesseract"):
                    return line.split()[1]
            return "Unknown"
        except Exception:
            return "Unknown"

    async def _install_tesseract(self) -> bool:
        """Attempt to install Tesseract"""
        system = platform.system()
        try:
            if system == "Darwin":  # macOS
                subprocess.run(["brew", "install", "tesseract"], check=True)
            elif system == "Linux":
                subprocess.run(["apt-get", "update"], check=True)
                subprocess.run(
                    ["apt-get", "install", "-y", "tesseract-ocr"], check=True
                )
                # Install language packs
                for lang in self.config.tesseract_languages:
                    subprocess.run(
                        ["apt-get", "install", "-y", f"tesseract-ocr-{lang}"],
                        check=False,
                    )  # Don't fail if language pack not available
            else:
                logger.warning(
                    f"Automatic Tesseract installation not supported on {system}"
                )
                return False
            return True
        except subprocess.CalledProcessError as e:
            logger.error(f"Failed to install Tesseract: {str(e)}")
            return False

    async def _setup_language_files(self) -> Optional[Path]:
        """Setup Tesseract language files - simplified version"""
        try:
            # First, let's find where Tesseract is actually looking
            result = subprocess.run(
                ["tesseract", "--print-parameters"],
                capture_output=True,
                text=True,
                timeout=5,
            )

            # Search for tessdata in the output
            for line in result.stdout.split("\n"):
                if "tessdata" in line.lower():
                    logger.info(f"Found tessdata reference: {line}")

            # Search common locations
            search_paths = [
                "/usr/share/tesseract-ocr/5/tessdata",
                "/usr/share/tesseract-ocr/tessdata",
                "/usr/share/tessdata",
                "/usr/local/share/tessdata",
                "/app/tessdata",
            ]

            for search_path in search_paths:
                path = Path(search_path)
                logger.info(f"Checking {path}...")
                if path.exists():
                    logger.info(f"✓ Found tessdata directory: {path}")
                    # List all files
                    for file in path.glob("*"):
                        logger.info(f"  - {file.name}")

            # Use system tessdata directory
            tessdata_dir = Path(
                "/usr/share/tesseract-ocr/5/tessdata"
            )  # Note: added /tessdata

            if not tessdata_dir.exists():
                # Fallback to other possible locations
                possible_paths = [
                    Path("/usr/share/tesseract-ocr/5/tessdata"),  # Added /tessdata
                    Path("/usr/share/tesseract-ocr/5"),
                    Path("/usr/share/tesseract-ocr/tessdata"),  # Common location
                    Path("/usr/share/tesseract-ocr/4.00/tessdata"),
                ]

                for path in possible_paths:
                    if path.exists():
                        tessdata_dir = path
                        logger.info(f"Using tessdata directory: {tessdata_dir}")
                        break

            if tessdata_dir.exists():
                # Check which languages are available
                available_langs = []
                for lang_file in tessdata_dir.glob("*.traineddata"):
                    available_langs.append(lang_file.stem)
                    logger.info(f"Found language file: {lang_file.name}")

                logger.info(f"Tessdata directory: {tessdata_dir}")
                logger.info(f"Available languages: {available_langs}")

                # Check if required languages are available
                missing = [
                    lang
                    for lang in self.config.tesseract_languages
                    if lang not in available_langs
                ]
                if missing:
                    logger.warning(f"Missing language files: {missing}")
                    # Try to find them in parent directory
                    parent_dir = tessdata_dir.parent
                    for lang in missing:
                        possible_files = list(parent_dir.glob(f"*{lang}*"))
                        if possible_files:
                            logger.info(f"Found {lang} in parent dir: {possible_files}")

                return tessdata_dir
            else:
                logger.warning(f"Tessdata directory not found: {tessdata_dir}")
                return None

        except Exception as e:
            logger.warning(f"Failed to find tessdata directory: {str(e)}")
            return None

    async def shutdown(self):
        """Shutdown OCR system"""
        # Tesseract doesn't require shutdown
        logger.info("OCR system shutdown complete")

    async def health_check(self) -> Dict[str, Any]:
        """Check OCR system health"""
        try:
            if not self.initialized:
                return {"healthy": False, "message": "OCR system not initialized"}

            # Check Tesseract availability
            is_installed = await self._check_tesseract_installation()
            version = (
                await self._get_tesseract_version() if is_installed else "Not installed"
            )

            # Check language files
            tessdata_dir = Path(os.environ.get("TESSDATA_PREFIX", ""))
            languages_available = []

            if tessdata_dir.exists():
                for lang in self.config.tesseract_languages:
                    lang_file = tessdata_dir / f"{lang}.traineddata"
                    languages_available.append(
                        {"language": lang, "available": lang_file.exists()}
                    )

            return {
                "healthy": is_installed,
                "message": "OCR system is healthy"
                if is_installed
                else "Tesseract not available",
                "tesseract_installed": is_installed,
                "tesseract_version": version,
                "languages": languages_available,
                "tessdata_dir": str(tessdata_dir) if tessdata_dir.exists() else "N/A",
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"OCR health check failed: {str(e)}",
                "error": str(e),
            }
