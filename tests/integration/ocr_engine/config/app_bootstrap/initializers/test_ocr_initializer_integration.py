import pytest

pytestmark = pytest.mark.integration

from ocr_engine.config.app_bootstrap.initializers.ocr import OCRInitializer


class TestOCRInitializerIntegration:
    """Integration tests for OCRInitializer (requires Tesseract)"""

    @pytest.fixture
    def real_config(self):
        from dataclasses import dataclass

        @dataclass
        class Config:
            tesseract_languages = ["eng"]
            tesseract_timeout = 30

        return Config()

    @pytest.mark.asyncio
    async def test_real_tesseract_check(self, real_config):
        ocr_initializer = OCRInitializer(real_config)

        try:
            is_installed = await ocr_initializer._check_tesseract_installation()
            assert isinstance(is_installed, bool)
            if is_installed:
                version = await ocr_initializer._get_tesseract_version()
                assert version != "Unknown"
        except Exception as e:
            pytest.fail(f"Integration test failed: {e}")

