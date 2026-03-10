"""
Production-grade test suite for ApplicationBootstrap.
Tests infrastructure initialization, error handling, and shutdown procedures.
"""
import asyncio
import logging
from datetime import datetime
from typing import Any, Dict
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from ocr_engine.config.app_bootstrap.application_bootstrap import \
    ApplicationBootstrap
from ocr_engine.config.factory import AppConfig, Environment
from ocr_engine.config.infrastructure.registry import infrastructure_registry

pytestmark = pytest.mark.unit


class TestApplicationBootstrap:
    """Unit tests for ApplicationBootstrap class"""

    @pytest.fixture(autouse=True)
    def reset_registry(self):
        """Reset infrastructure registry before each test."""
        from ocr_engine.config.infrastructure.registry import \
            infrastructure_registry

        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    @pytest.fixture
    def mock_config(self):
        """Create a mock AppConfig for testing"""
        config = Mock(spec=AppConfig)
        config.environment = Environment.DEVELOPMENT
        config.monitoring = Mock()
        config.database = Mock()
        config.cache = Mock()
        config.storage = Mock()
        config.ocr = Mock()
        return config

    @pytest.fixture
    def mock_initializers(self):
        """Create mock initializers for all components"""
        mocks = {
            "monitoring": AsyncMock(),
            "database": AsyncMock(),
            "cache": AsyncMock(),
            "storage": AsyncMock(),
            "ocr": AsyncMock(),
        }

        # Configure success responses
        for name, mock in mocks.items():
            mock.initialize.return_value = {
                "success": True,
                "message": f"{name} initialized successfully",
            }
            mock.shutdown.return_value = None
            mock.health_check.return_value = {
                "healthy": True,
                "message": f"{name} healthy",
            }
            mock.config = Mock()
            mock.initialized = True

        return mocks

    @pytest.fixture
    def bootstrap(self, mock_config, mock_initializers):
        """Create ApplicationBootstrap instance with mocked dependencies"""
        with patch.multiple(
            "ocr_engine.config.app_bootstrap.application_bootstrap",
            MonitoringInitializer=Mock(return_value=mock_initializers["monitoring"]),
            DatabaseInitializer=Mock(return_value=mock_initializers["database"]),
            CacheInitializer=Mock(return_value=mock_initializers["cache"]),
            StorageInitializer=Mock(return_value=mock_initializers["storage"]),
            OCRInitializer=Mock(return_value=mock_initializers["ocr"]),
        ):
            bootstrap = ApplicationBootstrap(mock_config)
            bootstrap.initializers = [
                ("monitoring", mock_initializers["monitoring"]),
                ("database", mock_initializers["database"]),
                ("cache", mock_initializers["cache"]),
                ("storage", mock_initializers["storage"]),
                ("ocr", mock_initializers["ocr"]),
            ]
            return bootstrap

    def test_initialization_clears_registry(self, mock_config):
        """Test that registry is cleared on initialization"""
        # Setup
        registry_mock = Mock()
        registry_mock.clear = Mock()

        with patch(
            "ocr_engine.config.app_bootstrap.application_bootstrap.infrastructure_registry",
            registry_mock,
        ):
            bootstrap = ApplicationBootstrap(mock_config)

            # Assert
            registry_mock.clear.assert_called_once()

    def test_register_initializers_order(self, mock_config):
        """Test that initializers are registered in correct order"""
        bootstrap = ApplicationBootstrap(mock_config)

        # Get the names of registered initializers
        initializer_names = [name for name, _ in bootstrap.initializers]

        # Assert order: monitoring first, dependencies in order
        assert initializer_names == [
            "monitoring",
            "database",
            "cache",
            "storage",
            "ocr",
        ]

    @pytest.mark.asyncio
    async def test_successful_initialization(self, bootstrap, mock_initializers):
        """Test successful initialization of all components"""
        # Execute
        result = await bootstrap.initialize()

        # Assert
        assert result["success"] is True
        assert result["environment"] == "development"
        assert "startup_time_ms" in result
        assert result["timestamp"] is not None

        # Verify all initializers were called
        for name, mock in mock_initializers.items():
            mock.initialize.assert_called_once()

        # Verify registry was marked as initialized
        assert bootstrap.initialized is True

    @pytest.mark.asyncio
    async def test_initialization_with_failed_component(
        self, bootstrap, mock_initializers
    ):
        """Test initialization when a component fails"""
        # Setup failure for database
        mock_initializers["database"].initialize.return_value = {
            "success": False,
            "message": "Database connection failed",
            "error": "Connection timeout",
        }

        # Execute
        result = await bootstrap.initialize()

        # Assert
        assert result["success"] is False
        assert "database" in str(result["errors"]).lower()
        assert bootstrap.initialized is False

    @pytest.mark.asyncio
    async def test_initialization_with_exception(self, bootstrap, mock_initializers):
        """Test initialization when a component raises an exception"""
        # Setup exception for storage
        mock_initializers["storage"].initialize.side_effect = Exception(
            "Storage service unavailable"
        )

        # Execute
        result = await bootstrap.initialize()

        # Assert
        assert result["success"] is False
        assert "storage" in str(result["errors"]).lower()
        assert bootstrap.initialized is False

    @pytest.mark.asyncio
    async def test_critical_error_in_production(self, mock_config, mock_initializers):
        """Test that critical errors fail initialization in production"""
        # Setup production environment
        mock_config.environment = Environment.PRODUCTION

        # Setup critical failure (database)
        mock_initializers["database"].initialize.return_value = {
            "success": False,
            "message": "Database connection failed",
        }

        with patch.multiple(
            "ocr_engine.config.app_bootstrap.application_bootstrap",
            MonitoringInitializer=Mock(return_value=mock_initializers["monitoring"]),
            DatabaseInitializer=Mock(return_value=mock_initializers["database"]),
            CacheInitializer=Mock(return_value=mock_initializers["cache"]),
            StorageInitializer=Mock(return_value=mock_initializers["storage"]),
            OCRInitializer=Mock(return_value=mock_initializers["ocr"]),
        ):
            bootstrap = ApplicationBootstrap(mock_config)
            result = await bootstrap.initialize()

            # Assert critical error fails in production
            assert result["success"] is False
            assert "database" in str(result["errors"]).lower()

    @pytest.mark.asyncio
    async def test_non_critical_error_causes_failure(
        self, mock_config, mock_initializers
    ):
        """Test that non-critical errors still fail initialization"""
        # Setup non-critical failure (ocr)
        mock_initializers["ocr"].initialize.return_value = {
            "success": False,
            "message": "OCR initialization failed",
        }

        with patch.multiple(
            "ocr_engine.config.app_bootstrap.application_bootstrap",
            MonitoringInitializer=Mock(return_value=mock_initializers["monitoring"]),
            DatabaseInitializer=Mock(return_value=mock_initializers["database"]),
            CacheInitializer=Mock(return_value=mock_initializers["cache"]),
            StorageInitializer=Mock(return_value=mock_initializers["storage"]),
            OCRInitializer=Mock(return_value=mock_initializers["ocr"]),
        ):
            bootstrap = ApplicationBootstrap(mock_config)
            result = await bootstrap.initialize()

            # Any error causes failure
            assert result["success"] is False
            assert "ocr" in str(result["errors"]).lower()

    @pytest.mark.asyncio
    async def test_shutdown_sequence(self, bootstrap, mock_initializers):
        """Test shutdown calls components in reverse order"""
        # Track actual call order
        actual_call_order = []

        # Wrap each shutdown to track order
        original_shutdowns = {}
        for name, mock in mock_initializers.items():
            original_shutdowns[name] = mock.shutdown

            async def tracked_shutdown(*args, _name=name, **kwargs):
                actual_call_order.append(_name)
                # Call the original
                if asyncio.iscoroutinefunction(original_shutdowns[_name]):
                    return await original_shutdowns[_name](*args, **kwargs)
                else:
                    return original_shutdowns[_name](*args, **kwargs)

            mock.shutdown = tracked_shutdown

        # First initialize
        await bootstrap.initialize()

        # Execute shutdown
        await bootstrap.shutdown()

        # Shutdown should happen in REVERSE order
        expected_order = ["ocr", "storage", "cache", "database", "monitoring"]

        assert (
            actual_call_order == expected_order
        ), f"Shutdown order incorrect. Got: {actual_call_order}, Expected: {expected_order}"

    @pytest.mark.asyncio
    async def test_shutdown_with_exception(self, bootstrap, mock_initializers):
        """Test shutdown handles exceptions gracefully"""
        # Setup exception during shutdown
        mock_initializers["database"].shutdown.side_effect = Exception(
            "Failed to close connection"
        )

        # Execute shutdown
        await bootstrap.shutdown()

        # Assert other components still shutdown
        for name, mock in mock_initializers.items():
            if name != "database":
                mock.shutdown.assert_called_once()

    @pytest.mark.asyncio
    async def test_health_check_all_healthy(self, bootstrap, mock_initializers):
        """Test health check when all components are healthy"""
        # Initialize first
        await bootstrap.initialize()

        # Execute health check
        health = await bootstrap.health_check()

        # Assert
        assert health["overall"] == "healthy"
        assert len(health["errors"]) == 0
        assert len(health["infrastructure"]) == len(mock_initializers)

        for name in mock_initializers.keys():
            assert name in health["infrastructure"]
            assert health["infrastructure"][name]["healthy"] is True

    @pytest.mark.asyncio
    async def test_health_check_with_unhealthy_component(
        self, bootstrap, mock_initializers
    ):
        """Test health check when a component is unhealthy"""
        # Setup unhealthy database
        mock_initializers["database"].health_check.return_value = {
            "healthy": False,
            "message": "Database connection lost",
        }

        # Initialize first
        await bootstrap.initialize()

        # Execute health check
        health = await bootstrap.health_check()

        # Assert
        assert health["overall"] == "unhealthy"
        assert len(health["errors"]) > 0
        assert "database" in str(health["errors"]).lower()

    @pytest.mark.asyncio
    async def test_health_check_with_exception(self, bootstrap, mock_initializers):
        """Test health check handles exceptions"""
        # Setup exception for storage health check
        mock_initializers["storage"].health_check.side_effect = Exception(
            "Health check failed"
        )

        # Initialize first
        await bootstrap.initialize()

        # Execute health check
        health = await bootstrap.health_check()

        # Assert
        assert health["overall"] == "unhealthy"
        assert "storage" in str(health["errors"]).lower()

    @pytest.mark.asyncio
    async def test_concurrent_initialization(self, mock_config):
        """Test that initialization handles concurrency correctly"""
        # Mock the infrastructure registry to avoid singleton issues
        with patch(
            "ocr_engine.config.app_bootstrap.application_bootstrap.infrastructure_registry"
        ) as mock_registry:
            mock_registry.clear = Mock()
            mock_registry.set_initialized = Mock()
            mock_registry.is_initialized = Mock(return_value=False)

            # Mock all initializers
            mock_initializers = {}
            initializer_names = ["monitoring", "database", "cache", "storage", "ocr"]

            for name in initializer_names:
                mock = AsyncMock()
                mock.initialize.return_value = {
                    "success": True,
                    "message": f"{name} initialized",
                }
                mock.shutdown.return_value = None
                mock.health_check.return_value = {"healthy": True}
                mock_initializers[name] = mock

            # Patch all initializer classes
            patches = {}
            for name in initializer_names:
                class_name = (
                    f"{name.upper()}Initializer"
                    if name == "ocr"
                    else f"{name.title()}Initializer"
                )
                patches[class_name] = Mock(return_value=mock_initializers[name])

            with patch.multiple(
                "ocr_engine.config.app_bootstrap.application_bootstrap", **patches
            ):
                # Create bootstrap instances
                bootstrap1 = ApplicationBootstrap(mock_config)
                bootstrap2 = ApplicationBootstrap(mock_config)

                # Initialize concurrently
                results = await asyncio.gather(
                    bootstrap1.initialize(),
                    bootstrap2.initialize(),
                    return_exceptions=True,
                )

                # Both should complete (not raise exceptions)
                assert all(
                    not isinstance(r, Exception) for r in results
                ), f"One or more initializations raised an exception: {results}"

                # Both should return dictionaries
                assert all(
                    isinstance(r, dict) for r in results
                ), f"Expected dictionaries, got: {results}"

    def test_results_structure(self, bootstrap):
        """Test that results structure is correct"""
        assert isinstance(bootstrap.results, dict)
        required_keys = [
            "success",
            "timestamp",
            "environment",
            "components",
            "errors",
            "warnings",
            "startup_time_ms",
        ]
        assert all(key in bootstrap.results for key in required_keys)

    @pytest.mark.asyncio
    async def test_initialize_component_logging(
        self, bootstrap, mock_initializers, caplog
    ):
        """Test that component initialization logs appropriately"""
        caplog.set_level(logging.INFO)

        # Execute
        await bootstrap._initialize_component(
            "test_component", mock_initializers["monitoring"]
        )

        # Assert logs
        assert "Initializing infrastructure: test_component..." in caplog.text
        assert "Infrastructure test_component initialized" in caplog.text

    @pytest.mark.asyncio
    async def test_initialize_component_with_error(
        self, bootstrap, mock_initializers, caplog
    ):
        """Test that component initialization errors are logged"""
        caplog.set_level(logging.ERROR)

        # Setup failure
        mock_initializers["monitoring"].initialize.return_value = {
            "success": False,
            "message": "Monitoring failed",
        }

        # Execute
        await bootstrap._initialize_component(
            "test_component", mock_initializers["monitoring"]
        )

        # Assert error log
        assert "Infrastructure test_component failed" in caplog.text
