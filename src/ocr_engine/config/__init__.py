"""
Configuration management for OCR Engine MVP
"""

from src.ocr_engine.config.config import Config, config # Export both class and instance
from src.ocr_engine.config.settings import settings, get_settings
from src.ocr_engine.config.bootstrap import Bootstrap, bootstrap  # export both class and instance
from src.ocr_engine.config.tesseract_setup import setup_tesseract_languages, is_tesseract_installed # export tesseract fns

__all__ = [
    'Config',
    'config',
    'settings',
    'get_settings',
    'Bootstrap',
    'bootstrap',
    'setup_tesseract_languages',
    'is_tesseract_installed'
]
