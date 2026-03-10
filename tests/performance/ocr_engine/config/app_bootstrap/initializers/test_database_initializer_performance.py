import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from ocr_engine.config.app_bootstrap.initializers.database import \
    DatabaseInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry

# Stress tests with explicit event loop management

pytestmark = pytest.mark.performance


@pytest.mark.performance
class TestStressTests:
    """Stress tests for DatabaseInitializer"""

    @pytest.fixture
    def mock_config_stress(self):
        """Mock configuration for stress tests"""
        config = Mock()
        config.uri = "mongodb://localhost:27017"
        config.database_name = "test_db"
        config.max_pool_size = 10
        config.min_pool_size = 5
        config.max_idle_time_ms = 30000
        return config

    @pytest.mark.asyncio
    @pytest.mark.timeout(30)
    async def test_multiple_concurrent_health_checks(self, mock_config_stress):
        """Test multiple concurrent health checks"""
        initializer = DatabaseInitializer(config=mock_config_stress)

        # Mock a stable client
        mock_client = AsyncMock()
        mock_client.admin = AsyncMock()
        mock_client.admin.command = AsyncMock()

        with patch(
            "ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient",
            return_value=mock_client,
        ):
            await initializer.initialize()

            # Reset the mock call count after initialization
            # (initialization makes 1 ping call)
            mock_client.admin.command.reset_mock()

            # Run many concurrent health checks
            tasks = []
            for _ in range(50):  # Reduced from 100 for faster tests
                task = asyncio.create_task(initializer.health_check())
                tasks.append(task)

            results = await asyncio.gather(*tasks)

            # All should succeed
            assert all(r["healthy"] for r in results)
            # Should be exactly 50 calls from health checks
            assert mock_client.admin.command.call_count == 50

    @pytest.mark.asyncio
    @pytest.mark.timeout(10)
    async def test_rapid_initialization_shutdown_cycles(self, mock_config_stress):
        """Test rapid initialization and shutdown cycles"""
        for i in range(10):  # Reduced from 20 for faster tests
            initializer = DatabaseInitializer(config=mock_config_stress)

            mock_client = AsyncMock()
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock()
            mock_client.close = AsyncMock()

            with patch(
                "ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient",
                return_value=mock_client,
            ):
                # Initialize
                result = await initializer.initialize()
                assert result["success"] is True

                # Health check
                health = await initializer.health_check()
                assert health["healthy"] is True

                # Shutdown
                await initializer.shutdown()
                mock_client.close.assert_called_once()

                # Clear registry for next iteration
                infrastructure_registry.clear()
