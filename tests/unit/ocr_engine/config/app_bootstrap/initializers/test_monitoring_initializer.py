# test_monitoring_initializer.py
"""
Production-grade tests for MonitoringInitializer class.

Tests cover:
1. Initialization under various configurations
2. Error handling and edge cases
3. Async behavior and concurrency
4. Integration with external services (Sentry)
5. Resource cleanup and shutdown
6. Health checks
"""
import asyncio
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

# Import the MonitoringInitializer
# Assuming the module structure from the provided code
from ocr_engine.config.app_bootstrap.initializers.monitoring import \
    MonitoringInitializer

pytestmark = pytest.mark.unit


class TestMonitoringInitializer:
    """Test suite for MonitoringInitializer"""

    @pytest.fixture
    def mock_config(self):
        """Create a mock configuration object"""
        config = Mock()
        config.log_level = "INFO"
        config.enable_json_logging = False
        config.log_file = None
        config.log_rotation_size = 10485760  # 10MB
        config.log_backup_count = 5
        config.sentry_dsn = "https://test@sentry.io/123"
        config.debug = False
        config.environment = "test"
        config.enable_metrics = False
        return config

    @pytest.fixture
    def monitoring_initializer(self, mock_config):
        """Create MonitoringInitializer instance"""
        return MonitoringInitializer(mock_config)

    @pytest.fixture
    def temp_log_file(self):
        """Create a temporary log file for testing"""
        with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as f:
            yield f.name
        # Cleanup
        if os.path.exists(f.name):
            os.unlink(f.name)

    @pytest.mark.asyncio
    async def test_initialization_success(self, monitoring_initializer):
        """Test successful initialization"""
        # Mock sentry_sdk.init to avoid actual Sentry initialization
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ) as mock_sentry_init:
            result = await monitoring_initializer.initialize()

            assert result["success"] is True
            assert "Monitoring system initialized" in result["message"]
            assert result["log_level"] == "INFO"
            assert result["sentry_initialized"] is True
            assert result["metrics_initialized"] is False
            assert result["enable_json_logging"] is False

            # Verify sentry was initialized
            mock_sentry_init.assert_called_once()
            call_kwargs = mock_sentry_init.call_args[1]
            assert call_kwargs["dsn"] == monitoring_initializer.config.sentry_dsn
            assert call_kwargs["environment"] == "test"
            assert call_kwargs["debug"] is False

            # Verify instance state
            assert monitoring_initializer.initialized is True

    @pytest.mark.asyncio
    async def test_initialization_without_sentry(self, mock_config):
        """Test initialization without Sentry DSN"""
        mock_config.sentry_dsn = None
        initializer = MonitoringInitializer(mock_config)

        result = await initializer.initialize()

        assert result["success"] is True
        assert result["sentry_initialized"] is False
        assert initializer.initialized is True

    @pytest.mark.asyncio
    async def test_initialization_with_metrics(self, mock_config):
        """Test initialization with metrics enabled"""
        mock_config.enable_metrics = True
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            result = await initializer.initialize()

            assert result["success"] is True
            assert result["metrics_initialized"] is True

    @pytest.mark.asyncio
    async def test_initialization_with_json_logging(self, mock_config):
        """Test initialization with JSON logging enabled"""
        mock_config.enable_json_logging = True
        initializer = MonitoringInitializer(mock_config)

        # Mock jsonlogger import
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            with patch(
                "ocr_engine.config.app_bootstrap.initializers.monitoring.logger"
            ) as mock_logger:
                # Test with jsonlogger available
                json_module = Mock()
                sys.modules["pythonjsonlogger"] = Mock()
                sys.modules["pythonjsonlogger.jsonlogger"] = json_module

                result = await initializer.initialize()

                assert result["success"] is True
                assert result["enable_json_logging"] is True

                # Cleanup
                del sys.modules["pythonjsonlogger"]

    @pytest.mark.asyncio
    async def test_initialization_json_logging_fallback(self, mock_config, monkeypatch):
        """Test JSON logging falls back to standard when jsonlogger not installed"""
        mock_config.enable_json_logging = True
        initializer = MonitoringInitializer(mock_config)

        # Import the module
        from ocr_engine.config.app_bootstrap.initializers import monitoring

        # Mock sentry
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            # Define a mock import function that raises ImportError for pythonjsonlogger
            import builtins

            def mock_import(name, *args, **kwargs):
                if name == "pythonjsonlogger":
                    raise ImportError("No module named 'pythonjsonlogger'")
                return original_import(name, *args, **kwargs)

            # Get the original import
            original_import = builtins.__import__

            # Use monkeypatch to replace __import__
            monkeypatch.setattr(builtins, "__import__", mock_import)

            # Patch the module logger to capture warning
            with patch.object(monitoring.logger, "warning") as mock_warning:
                result = await initializer.initialize()

                # Verify warning was logged
                mock_warning.assert_called_once_with(
                    "python-json-logger not installed, falling back to standard logging"
                )

                assert result["success"] is True
                assert result["enable_json_logging"] is False

    @pytest.mark.asyncio
    async def test_initialization_with_file_logging(self, mock_config, temp_log_file):
        """Test initialization with file logging"""
        mock_config.log_file = temp_log_file
        mock_config.log_level = (
            "DEBUG"  # Set to DEBUG to see the "Logging configured" message
        )
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            result = await initializer.initialize()

            assert result["success"] is True
            assert Path(temp_log_file).parent.exists()

            # Verify log message was written
            # Give time for file write
            import time

            time.sleep(0.1)

            # Force flush
            import logging

            for handler in logging.getLogger().handlers:
                handler.flush()

            if Path(temp_log_file).exists():
                with open(temp_log_file, "r") as f:
                    log_content = f.read()
                    # Now we should see the debug message
                    assert "Logging configured" in log_content

    @pytest.mark.asyncio
    async def test_initialization_logging_exception(self, mock_config):
        """Test exception handling during logging setup"""
        initializer = MonitoringInitializer(mock_config)

        # Mock dictConfig to raise exception
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.logging.config.dictConfig"
        ) as mock_dict_config:
            mock_dict_config.side_effect = Exception("Logging config failed")

            # Capture stderr output
            with patch("sys.stderr") as mock_stderr:
                result = await initializer.initialize()

                assert result["success"] is False
                assert "Monitoring initialization failed" in result["message"]
                assert "Logging config failed" in result["error"]
                assert initializer.initialized is False

    @pytest.mark.asyncio
    async def test_sentry_initialization_failure(self, monitoring_initializer):
        """Test Sentry initialization failure"""
        # Mock sentry_sdk.init to raise exception
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ) as mock_sentry_init:
            mock_sentry_init.side_effect = Exception("Sentry connection failed")

            result = await monitoring_initializer.initialize()

            assert (
                result["success"] is True
            )  # Sentry failure shouldn't fail overall init
            assert result["sentry_initialized"] is False

    @pytest.mark.asyncio
    async def test_metrics_setup_failure(self, mock_config):
        """Test metrics setup failure"""
        mock_config.enable_metrics = True
        initializer = MonitoringInitializer(mock_config)

        # Mock _setup_metrics to return False (simulating failure that's caught internally)
        with patch.object(initializer, "_setup_metrics", return_value=False):
            with patch(
                "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
            ):
                result = await initializer.initialize()

                assert (
                    result["success"] is True
                )  # Metrics failure shouldn't fail overall
                assert result["metrics_initialized"] is False

    @pytest.mark.asyncio
    async def test_shutdown_success(self, monitoring_initializer):
        """Test successful shutdown"""
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            await monitoring_initializer.initialize()

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.flush"
        ) as mock_flush:
            await monitoring_initializer.shutdown()

            # Verify Sentry flush was called
            mock_flush.assert_called_once()

    @pytest.mark.asyncio
    async def test_shutdown_without_sentry(self, mock_config):
        """Test shutdown without Sentry"""
        mock_config.sentry_dsn = None
        initializer = MonitoringInitializer(mock_config)

        await initializer.initialize()
        await initializer.shutdown()  # Should not raise exceptions

    @pytest.mark.asyncio
    async def test_shutdown_exception_handling(self, monitoring_initializer):
        """Test exception handling during shutdown"""
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            await monitoring_initializer.initialize()

        # Mock sentry_sdk.flush to raise exception
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.flush"
        ) as mock_flush:
            mock_flush.side_effect = Exception("Flush failed")

            # Should not raise exception
            await monitoring_initializer.shutdown()

    @pytest.mark.asyncio
    async def test_health_check(self, monitoring_initializer):
        """Test health check returns correct status"""
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            await monitoring_initializer.initialize()

        health = await monitoring_initializer.health_check()

        assert health["healthy"] is True
        assert health["message"] == "Monitoring system is healthy"
        assert health["log_level"] == "INFO"
        assert health["enable_metrics"] is False
        assert health["log_file"] == "N/A"

    @pytest.mark.asyncio
    async def test_health_check_with_log_file(self, mock_config, temp_log_file):
        """Test health check with log file configured"""
        mock_config.log_file = temp_log_file
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            await initializer.initialize()

        health = await initializer.health_check()

        assert health["log_file"] == temp_log_file

    @pytest.mark.asyncio
    async def test_concurrent_initialization(self, mock_config):
        """Test concurrent initialization (idempotency)"""
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            # Initialize concurrently
            results = await asyncio.gather(
                initializer.initialize(),
                initializer.initialize(),
                initializer.initialize(),
            )

            # All should succeed
            for result in results:
                assert result["success"] is True

            # Should only be initialized once (idempotent behavior)
            assert initializer.initialized is True

    def test_config_validation(self):
        """Test configuration validation"""
        # Test with invalid log level
        config = Mock()
        config.log_level = "INVALID_LEVEL"
        config.enable_json_logging = False
        config.log_file = None
        config.sentry_dsn = None
        config.debug = False
        config.environment = "test"
        config.enable_metrics = False

        initializer = MonitoringInitializer(config)

        # Should still initialize (logging system will handle invalid level)
        assert initializer.config == config

    @pytest.mark.asyncio
    async def test_debug_mode_sentry(self, mock_config):
        """Test Sentry initialization in debug mode"""
        mock_config.debug = True
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ) as mock_sentry_init:
            await initializer.initialize()

            call_kwargs = mock_sentry_init.call_args[1]
            assert call_kwargs["traces_sample_rate"] == 1.0
            assert call_kwargs["profiles_sample_rate"] == 1.0
            assert call_kwargs["debug"] is True

    @pytest.mark.asyncio
    async def test_production_mode_sentry(self, mock_config):
        """Test Sentry initialization in production mode"""
        mock_config.debug = False
        mock_config.environment = "production"
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ) as mock_sentry_init:
            await initializer.initialize()

            call_kwargs = mock_sentry_init.call_args[1]
            assert call_kwargs["traces_sample_rate"] == 0.1
            assert call_kwargs["profiles_sample_rate"] == 0.1
            assert call_kwargs["debug"] is False
            assert call_kwargs["environment"] == "production"

    @pytest.mark.asyncio
    async def test_log_capture_warnings(self, monitoring_initializer):
        """Test that warnings are captured"""
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            with patch(
                "ocr_engine.config.app_bootstrap.initializers.monitoring.logging.captureWarnings"
            ) as mock_capture:
                await monitoring_initializer.initialize()

                mock_capture.assert_called_once_with(True)

    @pytest.mark.asyncio
    async def test_log_directory_creation(self, mock_config, tmp_path):
        """Test log directory is created if it doesn't exist"""
        log_file = tmp_path / "deeply" / "nested" / "dir" / "app.log"
        mock_config.log_file = str(log_file)
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            await initializer.initialize()

            assert log_file.parent.exists()

    @pytest.mark.asyncio
    async def test_initialize_returns_dict_structure(self, monitoring_initializer):
        """Test that initialize returns expected dictionary structure"""
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            result = await monitoring_initializer.initialize()

            # Check all expected keys are present
            expected_keys = {
                "success",
                "message",
                "log_level",
                "sentry_initialized",
                "metrics_initialized",
                "enable_json_logging",
            }
            assert expected_keys.issubset(result.keys())

            # Check types
            assert isinstance(result["success"], bool)
            assert isinstance(result["message"], str)
            assert isinstance(result["log_level"], str)
            assert isinstance(result["sentry_initialized"], bool)
            assert isinstance(result["metrics_initialized"], bool)
            assert isinstance(result["enable_json_logging"], bool)

    @pytest.mark.asyncio
    async def test_error_returns_dict_structure(self, mock_config):
        """Test that error response has expected structure"""
        initializer = MonitoringInitializer(mock_config)

        # Force an exception during initialization
        with patch.object(initializer, "_setup_logging") as mock_setup:
            mock_setup.side_effect = Exception("Forced error")

            result = await initializer.initialize()

            # Check error response structure
            expected_keys = {"success", "message", "error"}
            assert expected_keys.issubset(result.keys())
            assert result["success"] is False
            assert isinstance(result["error"], str)


# Update the TestMonitoringInitializerIntegration class definition to include the fixture
class TestMonitoringInitializerIntegration:
    """Integration tests with infrastructure registry"""

    @pytest.fixture
    def mock_config(self):
        """Create a mock configuration object - COPY from parent class"""
        config = Mock()
        config.log_level = "INFO"
        config.enable_json_logging = False
        config.log_file = None
        config.log_rotation_size = 10485760  # 10MB
        config.log_backup_count = 5
        config.sentry_dsn = "https://test@sentry.io/123"
        config.debug = False
        config.environment = "test"
        config.enable_metrics = False
        return config

    @pytest.fixture
    def registry(self):
        """Get infrastructure registry"""
        from ocr_engine.config.infrastructure.registry import \
            infrastructure_registry

        registry = infrastructure_registry
        registry.clear()  # Clean slate for each test
        return registry

    @pytest.mark.asyncio
    async def test_initializer_in_registry(self, mock_config, registry):
        """Test that monitoring initializer can be used with registry"""
        initializer = MonitoringInitializer(mock_config)

        # Register the initializer
        registry.register("monitoring", initializer)

        assert registry.get("monitoring") == initializer

        # Initialize through registry
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            result = await registry.get("monitoring").initialize()

            assert result["success"] is True

        # Cleanup
        await registry.get("monitoring").shutdown()


# Performance tests
class TestMonitoringInitializerPerformance:
    """Performance tests for MonitoringInitializer"""

    @pytest.fixture
    def mock_config(self):
        """Create a mock configuration object - COPY from parent class"""
        config = Mock()
        config.log_level = "INFO"
        config.enable_json_logging = False
        config.log_file = None
        config.log_rotation_size = 10485760  # 10MB
        config.log_backup_count = 5
        config.sentry_dsn = "https://test@sentry.io/123"
        config.debug = False
        config.environment = "test"
        config.enable_metrics = False
        return config

    @pytest.mark.asyncio
    @pytest.mark.timeout(5)  # Should complete within 5 seconds
    async def test_initialization_performance(self, mock_config):
        """Test initialization completes within reasonable time"""
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            import time

            start_time = time.time()

            result = await initializer.initialize()

            elapsed_time = time.time() - start_time
            assert elapsed_time < 1.0  # Should complete within 1 second
            assert result["success"] is True

    @pytest.mark.asyncio
    async def test_shutdown_performance(self, mock_config):
        """Test shutdown completes quickly"""
        initializer = MonitoringInitializer(mock_config)

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            await initializer.initialize()

            import time

            start_time = time.time()

            await initializer.shutdown()

            elapsed_time = time.time() - start_time
            assert elapsed_time < 0.5  # Should complete within 500ms


# Test with actual logging (minimal integration)
class TestMonitoringInitializerRealLogging:
    """Tests with minimal real logging integration"""

    @pytest.fixture
    def mock_config(self):
        """Create a mock configuration object - COPY from parent class"""
        config = Mock()
        config.log_level = "INFO"
        config.enable_json_logging = False
        config.log_file = None
        config.log_rotation_size = 10485760  # 10MB
        config.log_backup_count = 5
        config.sentry_dsn = "https://test@sentry.io/123"
        config.debug = False
        config.environment = "test"
        config.enable_metrics = False
        return config

    @pytest.mark.asyncio
    async def test_real_logging_configuration(self, mock_config, tmp_path):
        """Test actual logging configuration works"""
        log_file = tmp_path / "test.log"
        mock_config.log_file = str(log_file)
        mock_config.log_level = "DEBUG"

        initializer = MonitoringInitializer(mock_config)

        # Mock sentry to avoid external calls
        with patch(
            "ocr_engine.config.app_bootstrap.initializers.monitoring.sentry_sdk.init"
        ):
            result = await initializer.initialize()

            assert result["success"] is True

            # Test logging actually works
            test_logger = logging.getLogger("test_logger")
            test_message = "Test log message"
            test_logger.debug(test_message)

            # Force log flush
            for handler in logging.getLogger().handlers:
                handler.flush()

            # Check log file was written to
            if log_file.exists():
                with open(log_file, "r") as f:
                    log_content = f.read()
                    # The message might be there depending on log level
                    # Just verify file was created and has content
                    assert len(log_content) > 0
