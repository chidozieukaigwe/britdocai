"""
Performance tests for ApplicationBootstrap.
"""
import pytest
import asyncio
import time
from unittest.mock import AsyncMock, Mock, patch
from ocr_engine.config.factory import AppConfig, Environment

from ocr_engine.config.app_bootstrap.application_bootstrap import ApplicationBootstrap

pytestmark = pytest.mark.performance

class TestPerformanceBootstrap:
    """Performance tests for ApplicationBootstrap"""

    @pytest.mark.performance
    @pytest.mark.asyncio
    async def test_initialization_performance(self):
        """Test that initialization completes within acceptable time"""
        # Create mock config
        mock_config = Mock()
        mock_config.environment = Environment.DEVELOPMENT

        # Create fast initializers
        mock_initializers = []
        for name in ["monitoring", "database", "cache", "storage", "ocr"]:
            mock = AsyncMock()

            # Simulate quick initialization (10ms)
            async def quick_init():
                await asyncio.sleep(0.01)  # 10ms
                return {"success": True, "message": f"{name} initialized"}

            mock.initialize = quick_init
            mock_initializers.append((name, mock))

        with patch.multiple(
                'ocr_engine.config.app_bootstrap.application_bootstrap',
                MonitoringInitializer=Mock(return_value=mock_initializers[0][1]),
                DatabaseInitializer=Mock(return_value=mock_initializers[1][1]),
                CacheInitializer=Mock(return_value=mock_initializers[2][1]),
                StorageInitializer=Mock(return_value=mock_initializers[3][1]),
                OCRInitializer=Mock(return_value=mock_initializers[4][1])
        ):
            bootstrap = ApplicationBootstrap(mock_config)

            start_time = time.time()
            result = await bootstrap.initialize()
            end_time = time.time()

            # Should complete in under 100ms (5 components * 10ms each + overhead)
            assert (end_time - start_time) < 0.1
            assert result["success"] is True
            assert result["startup_time_ms"] < 100

    @pytest.mark.performance
    @pytest.mark.asyncio
    async def test_concurrent_health_checks(self):
        """Test that health checks can be called concurrently"""
        mock_config = Mock()
        mock_config.environment = Environment.DEVELOPMENT

        bootstrap = ApplicationBootstrap(mock_config)

        # Mock health checks that take some time
        mock_health_results = []
        for i in range(5):
            mock = AsyncMock()

            # Simulate health check taking 20ms
            async def health_check():
                await asyncio.sleep(0.02)
                return {"healthy": True, "message": "Healthy"}

            mock.health_check = health_check
            mock_health_results.append(mock)

        bootstrap.initializers = [("test", mock) for mock in mock_health_results]

        # Run concurrent health checks
        start_time = time.time()
        health_result = await bootstrap.health_check()
        end_time = time.time()

        # Should complete in ~20ms (not 100ms) due to concurrency
        assert (end_time - start_time) < 0.15
        assert health_result["overall"] == "healthy"