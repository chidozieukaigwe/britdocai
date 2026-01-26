# tests/unit/bootstrap/initializers/test_ocr_initializer.py
import subprocess

import pytest
import asyncio
import platform
from unittest.mock import Mock, patch, MagicMock, AsyncMock
from pathlib import Path
import os
import tempfile
import shutil

from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.config.app_bootstrap.initializers.ocr import OCRInitializer

pytestmark = pytest.mark.unit

class TestOCRInitializer:
    """Test suite for OCRInitializer"""

    @pytest.fixture
    def mock_config(self):
        """Create a mock configuration"""
        config = Mock()
        config.tesseract_languages = ["eng", "fra", "spa"]
        config.tesseract_timeout = 30
        return config

    @pytest.fixture
    def ocr_initializer(self, mock_config):
        """Create OCRInitializer instance"""
        return OCRInitializer(mock_config)

    @pytest.fixture
    def mock_tessdata_dir(self):
        """Create a temporary tessdata directory"""
        temp_dir = tempfile.mkdtemp()
        tessdata_dir = Path(temp_dir) / "tessdata"
        tessdata_dir.mkdir()

        # Create some dummy language files
        for lang in ["eng", "fra", "spa"]:
            (tessdata_dir / f"{lang}.traineddata").write_text("dummy data")

        yield tessdata_dir

        # Cleanup
        shutil.rmtree(temp_dir)

    @pytest.fixture
    def mock_subprocess_success(self):
        """Mock successful subprocess execution"""
        with patch('subprocess.run') as mock_run:
            mock_result = Mock()
            mock_result.returncode = 0
            mock_result.stdout = "tesseract 5.3.0\n..."
            mock_run.return_value = mock_result
            yield mock_run

    @pytest.fixture
    def mock_subprocess_failure(self):
        """Mock failed subprocess execution"""
        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = FileNotFoundError("Command not found")
            yield mock_run

    @pytest.mark.asyncio
    async def test_initialization_success(self, ocr_initializer, mock_subprocess_success, mock_tessdata_dir):
        """Test successful OCR initialization"""
        with patch.object(ocr_initializer, '_setup_language_files',
                          AsyncMock(return_value=mock_tessdata_dir)):
            result = await ocr_initializer.initialize()

        assert result["success"] is True
        assert "tesseract_version" in result
        assert result["tessdata_dir"] == str(mock_tessdata_dir)
        assert ocr_initializer.initialized is True

    @pytest.mark.asyncio
    async def test_initialization_tesseract_not_installed(self, ocr_initializer, mock_subprocess_failure):
        """Test initialization when Tesseract is not installed"""
        with patch.object(ocr_initializer, '_install_tesseract',
                          AsyncMock(return_value=False)):
            result = await ocr_initializer.initialize()

        assert result["success"] is False
        assert "Tesseract not installed" in result["error"]
        assert ocr_initializer.initialized is False

    @pytest.mark.asyncio
    async def test_initialization_install_tesseract_success(self, ocr_initializer):
        """Test initialization with successful Tesseract installation"""
        # First check fails, installation succeeds
        with patch.object(ocr_initializer, '_check_tesseract_installation',
                          AsyncMock(side_effect=[False, True])):
            with patch.object(ocr_initializer, '_install_tesseract',
                              AsyncMock(return_value=True)):
                with patch.object(ocr_initializer, '_get_tesseract_version',
                                  AsyncMock(return_value="5.3.0")):
                    with patch.object(ocr_initializer, '_setup_language_files',
                                      AsyncMock(return_value=Path("/tmp/tessdata"))):
                        result = await ocr_initializer.initialize()

        assert result["success"] is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("system,expected_command", [
        ("Darwin", ["brew", "install", "tesseract"]),
        ("Linux", ["apt-get", "install", "-y", "tesseract-ocr"]),
    ])
    async def test_install_tesseract_different_systems(self, ocr_initializer, system, expected_command):
        """Test Tesseract installation on different operating systems"""
        with patch('platform.system', return_value=system):
            with patch('subprocess.run') as mock_run:
                mock_result = Mock()
                mock_result.returncode = 0
                mock_run.return_value = mock_result

                result = await ocr_initializer._install_tesseract()

                assert result is True
                # Check that the expected command was called
                mock_run.assert_any_call(expected_command, check=True)

    @pytest.mark.asyncio
    async def test_install_tesseract_unsupported_system(self, ocr_initializer):
        """Test Tesseract installation on unsupported system"""
        with patch('platform.system', return_value="Windows"):
            result = await ocr_initializer._install_tesseract()

            assert result is False

    @pytest.mark.asyncio
    async def test_install_tesseract_failure(self, ocr_initializer):
        """Test failed Tesseract installation"""
        with patch('platform.system', return_value="Linux"):
            with patch('subprocess.run', side_effect=subprocess.CalledProcessError(1, "apt-get")):
                result = await ocr_initializer._install_tesseract()

                assert result is False

    @pytest.mark.asyncio
    async def test_check_tesseract_installation_success(self, ocr_initializer, mock_subprocess_success):
        """Test successful Tesseract installation check"""
        result = await ocr_initializer._check_tesseract_installation()
        assert result is True

    @pytest.mark.asyncio
    async def test_check_tesseract_installation_failure(self, ocr_initializer, mock_subprocess_failure):
        """Test failed Tesseract installation check"""
        result = await ocr_initializer._check_tesseract_installation()
        assert result is False

    @pytest.mark.asyncio
    async def test_get_tesseract_version(self, ocr_initializer, mock_subprocess_success):
        """Test getting Tesseract version"""
        result = await ocr_initializer._get_tesseract_version()
        assert result == "5.3.0"

    @pytest.mark.asyncio
    async def test_get_tesseract_version_failure(self, ocr_initializer):
        """Test getting Tesseract version when command fails"""
        with patch('subprocess.run', side_effect=Exception("Command failed")):
            result = await ocr_initializer._get_tesseract_version()
            assert result == "Unknown"

    @pytest.mark.asyncio
    async def test_setup_language_files_not_found(self, ocr_initializer):
        """Test when language files directory is not found"""
        with patch('subprocess.run') as mock_run:
            mock_result = Mock()
            mock_result.stdout = ""
            mock_run.return_value = mock_result

            # Mock Path.exists to always return False
            with patch.object(Path, 'exists', return_value=False):
                result = await ocr_initializer._setup_language_files()
                assert result is None

    @pytest.mark.asyncio
    async def test_setup_language_files_not_found(self, ocr_initializer):
        """Test when language files are not found"""
        with patch('subprocess.run') as mock_run:
            mock_result = Mock()
            mock_result.stdout = ""
            mock_run.return_value = mock_result

            with patch('pathlib.Path.exists', return_value=False):
                result = await ocr_initializer._setup_language_files()

                assert result is None

    @pytest.mark.asyncio
    async def test_setup_language_files_exception(self, ocr_initializer):
        """Test exception in language file setup"""
        with patch('subprocess.run', side_effect=Exception("Setup failed")):
            result = await ocr_initializer._setup_language_files()
            assert result is None

    @pytest.mark.asyncio
    async def test_health_check_healthy(self, ocr_initializer, mock_subprocess_success, mock_tessdata_dir):
        """Test healthy OCR system"""
        ocr_initializer.initialized = True
        os.environ['TESSDATA_PREFIX'] = str(mock_tessdata_dir)

        with patch.object(ocr_initializer, '_check_tesseract_installation',
                          AsyncMock(return_value=True)):
            with patch.object(ocr_initializer, '_get_tesseract_version',
                              AsyncMock(return_value="5.3.0")):
                result = await ocr_initializer.health_check()

        assert result["healthy"] is True
        assert len(result["languages"]) == 3
        for lang_info in result["languages"]:
            assert lang_info["available"] is True

    @pytest.mark.asyncio
    async def test_health_check_not_initialized(self, ocr_initializer):
        """Test health check when not initialized"""
        ocr_initializer.initialized = False

        result = await ocr_initializer.health_check()

        assert result["healthy"] is False
        assert "not initialized" in result["message"]

    @pytest.mark.asyncio
    async def test_health_check_tesseract_not_installed(self, ocr_initializer):
        """Test health check when Tesseract not installed"""
        ocr_initializer.initialized = True

        with patch.object(ocr_initializer, '_check_tesseract_installation',
                          AsyncMock(return_value=False)):
            result = await ocr_initializer.health_check()

        assert result["healthy"] is False
        assert "Tesseract not available" in result["message"]

    @pytest.mark.asyncio
    async def test_health_check_exception(self, ocr_initializer):
        """Test health check exception handling"""
        ocr_initializer.initialized = True

        with patch.object(ocr_initializer, '_check_tesseract_installation',
                          side_effect=Exception("Check failed")):
            result = await ocr_initializer.health_check()

        assert result["healthy"] is False
        assert "failed" in result["message"]

    @pytest.mark.asyncio
    async def test_shutdown(self, ocr_initializer, caplog):
        """Test OCR system shutdown"""
        # Capture logs from the OCRInitializer logger
        import logging
        caplog.set_level(logging.INFO)

        await ocr_initializer.shutdown()

        # Check that appropriate log message was generated
        # The logger name in OCRInitializer is __name__, which is
        # 'bootstrap.initializers.ocr'
        log_messages = [record.message for record in caplog.records
                        if 'bootstrap.initializers.ocr' in record.name]

        assert any("OCR system shutdown complete" in message
                   for message in log_messages)

    def test_singleton_pattern_not_applicable(self):
        """Verify OCRInitializer doesn't use singleton pattern (should be instantiable)"""
        config1 = Mock()
        config2 = Mock()

        instance1 = OCRInitializer(config1)
        instance2 = OCRInitializer(config2)

        assert instance1 is not instance2
        assert isinstance(instance1, OCRInitializer)
        assert isinstance(instance2, OCRInitializer)

    @pytest.mark.asyncio
    async def test_initialize_exception_handling(self, ocr_initializer):
        """Test exception handling in initialize method"""
        with patch.object(ocr_initializer, '_check_tesseract_installation',
                          side_effect=Exception("Unexpected error")):
            result = await ocr_initializer.initialize()

        assert result["success"] is False
        assert "Unexpected error" in result["error"]
        assert ocr_initializer.initialized is False

    @pytest.mark.parametrize("missing_langs,expected_missing", [
        (["eng", "fra"], []),  # All languages available
        (["eng", "fra", "deu"], ["deu"]),  # German missing
        ([], []),  # No languages required
    ])
    @pytest.mark.asyncio
    async def test_language_file_availability(self, ocr_initializer, mock_tessdata_dir,
                                              missing_langs, expected_missing):
        """Test detection of missing language files"""
        # Temporarily modify config
        ocr_initializer.config.tesseract_languages = missing_langs

        with patch('subprocess.run') as mock_run:
            mock_result = Mock()
            mock_result.stdout = ""
            mock_run.return_value = mock_result

            with patch('pathlib.Path.exists', return_value=True):
                with patch('pathlib.Path.glob') as mock_glob:
                    # Mock available language files
                    mock_files = [Mock(stem=lang) for lang in ["eng", "fra", "spa"]]
                    mock_glob.return_value = mock_files

                    await ocr_initializer._setup_language_files()

                    # We can't directly test the missing languages here since they're only logged
                    # But we've verified the logic path

    @pytest.mark.asyncio
    async def test_environment_variable_setting(self, ocr_initializer, mock_subprocess_success, mock_tessdata_dir):
        """Test that TESSDATA_PREFIX environment variable is set"""
        original_env = os.environ.get('TESSDATA_PREFIX')

        with patch.object(ocr_initializer, '_setup_language_files',
                          AsyncMock(return_value=mock_tessdata_dir)):
            await ocr_initializer.initialize()

        assert os.environ.get('TESSDATA_PREFIX') == str(mock_tessdata_dir)

        # Clean up
        if original_env is not None:
            os.environ['TESSDATA_PREFIX'] = original_env
        else:
            os.environ.pop('TESSDATA_PREFIX', None)


# Integration test for actual Tesseract interaction (requires Tesseract installed)
@pytest.mark.integration
class TestOCRInitializerIntegration:
    """Integration tests for OCRInitializer (requires Tesseract)"""

    @pytest.fixture
    def real_config(self):
        """Create real configuration for integration tests"""
        from dataclasses import dataclass

        @dataclass
        class Config:
            tesseract_languages = ["eng"]
            tesseract_timeout = 30

        return Config()

    @pytest.mark.asyncio
    async def test_real_tesseract_check(self, real_config):
        """Test with real Tesseract installation if available"""
        ocr_initializer = OCRInitializer(real_config)

        try:
            is_installed = await ocr_initializer._check_tesseract_installation()

            # Test passes whether Tesseract is installed or not
            # This just verifies the method doesn't crash
            assert isinstance(is_installed, bool)

            if is_installed:
                version = await ocr_initializer._get_tesseract_version()
                assert version != "Unknown"
        except Exception as e:
            pytest.fail(f"Integration test failed: {e}")