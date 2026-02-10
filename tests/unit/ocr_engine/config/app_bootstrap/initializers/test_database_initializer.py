# tests/unit/bootstrap/initializers/test_database.py
import pytest
import asyncio
from unittest.mock import AsyncMock, Mock, patch
from motor.motor_asyncio import AsyncIOMotorClient
from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.config.app_bootstrap.initializers.database import DatabaseInitializer

pytestmark = pytest.mark.unit

# Module-level fixtures (available to all tests)
@pytest.fixture
def mock_config():
    """Mock configuration"""
    config = Mock()
    config.uri = "mongodb://localhost:27017"
    config.database_name = "test_db"
    config.max_pool_size = 10
    config.min_pool_size = 5
    config.max_idle_time_ms = 30000
    return config


@pytest.fixture
def mock_client():
    """Mock MongoDB client"""
    return AsyncMock(spec=AsyncIOMotorClient)


@pytest.fixture
def mock_database():
    """Mock MongoDB database"""
    return AsyncMock()


@pytest.fixture
def mock_collection():
    """Mock MongoDB collection"""
    return AsyncMock()


@pytest.fixture
def initializer(mock_config):
    """Create DatabaseInitializer instance"""
    return DatabaseInitializer(config=mock_config)


@pytest.fixture(autouse=True)
def reset_registry():
    """Reset infrastructure registry before each test"""
    infrastructure_registry.clear()
    yield
    infrastructure_registry.clear()


# Regular test class using pytest.mark.asyncio
class TestDatabaseInitializer:
    """Test suite for DatabaseInitializer class"""

    @pytest.mark.asyncio
    async def test_initialize_success(self, initializer, mock_config, mock_client, mock_database, mock_collection):
        """Test successful initialization"""
        # Mock the MongoDB client creation - patch the imported alias
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                   return_value=mock_client) as mock_mongo_client:
            # Mock the database
            mock_client.__getitem__.return_value = mock_database

            # Mock admin command for ping
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock()

            # Mock collection for indexes
            mock_database.documents = mock_collection
            mock_collection.create_index = AsyncMock()

            # Execute initialization
            result = await initializer.initialize()

            # Assertions
            assert result["success"] is True
            assert result["message"] == f"MongoDB connected to {mock_config.database_name}"
            assert result["database"] == mock_config.database_name
            assert initializer.initialized is True

            # Verify client creation with correct parameters
            mock_mongo_client.assert_called_once_with(
                mock_config.uri,
                maxPoolSize=mock_config.max_pool_size,
                minPoolSize=mock_config.min_pool_size,
                maxIdleTimeMS=mock_config.max_idle_time_ms
            )

            # Verify connection test
            mock_client.admin.command.assert_called_once_with('ping')

            # Verify database access
            mock_client.__getitem__.assert_called_once_with(mock_config.database_name)

            # Verify index creation
            assert mock_collection.create_index.call_count == 4
            expected_indexes = [
                ("document_id", {"unique": True}),
                ("status", {}),
                ("created_at", {}),
                ("user_id", {})
            ]
            for call, (field, kwargs) in zip(mock_collection.create_index.call_args_list, expected_indexes):
                assert call[0][0] == field
                if kwargs:
                    assert call[1] == kwargs

            # Verify registry registration
            assert infrastructure_registry.get("mongodb_client") == mock_client
            assert infrastructure_registry.get("mongodb_database") == mock_database

    @pytest.mark.asyncio
    async def test_initialize_connection_failure(self, initializer, mock_config):
        """Test initialization when connection fails"""
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                   side_effect=Exception("Connection refused")):
            result = await initializer.initialize()

            assert result["success"] is False
            assert "MongoDB initialization failed" in result["message"]
            assert "Connection refused" in result["error"]
            assert initializer.initialized is False

            # Verify registry is empty
            assert infrastructure_registry.get("mongodb_client") is None
            assert infrastructure_registry.get("mongodb_database") is None

    @pytest.mark.asyncio
    async def test_initialize_ping_failure(self, initializer, mock_config, mock_client):
        """Test initialization when ping command fails"""
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock(side_effect=Exception("Authentication failed"))

            result = await initializer.initialize()

            assert result["success"] is False
            assert "MongoDB initialization failed" in result["message"]
            assert initializer.initialized is False

    @pytest.mark.asyncio
    async def test_initialize_index_creation_failure(self, initializer, mock_config, mock_client, mock_database,
                                                     mock_collection):
        """Test initialization when index creation fails but connection succeeds"""
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
            mock_client.__getitem__.return_value = mock_database
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock()

            # Mock index creation failure
            mock_database.documents = mock_collection
            mock_collection.create_index = AsyncMock(side_effect=Exception("Index creation error"))

            result = await initializer.initialize()

            # Should still succeed because index creation failure is logged but doesn't fail initialization
            assert result["success"] is True
            assert initializer.initialized is True

            # Verify registry is populated
            assert infrastructure_registry.get("mongodb_client") == mock_client
            assert infrastructure_registry.get("mongodb_database") == mock_database

    @pytest.mark.asyncio
    async def test_create_indexes_success(self, initializer, mock_database, mock_collection):
        """Test successful index creation"""
        mock_database.documents = mock_collection
        mock_collection.create_index = AsyncMock()

        await initializer._create_indexes(mock_database)

        assert mock_collection.create_index.call_count == 4
        expected_calls = [
            ("document_id", {"unique": True}),
            ("status", {}),
            ("created_at", {}),
            ("user_id", {})
        ]

        for i, (field, kwargs) in enumerate(expected_calls):
            call_args = mock_collection.create_index.call_args_list[i]
            assert call_args[0][0] == field
            if kwargs:
                assert call_args[1] == kwargs

    @pytest.mark.asyncio
    async def test_create_indexes_with_exception(self, initializer, mock_database, mock_collection, caplog):
        """Test index creation with exception"""
        mock_database.documents = mock_collection
        mock_collection.create_index = AsyncMock(side_effect=Exception("Permission denied"))

        await initializer._create_indexes(mock_database)

        # Verify warning was logged
        assert "Failed to create database indexes" in caplog.text

    @pytest.mark.asyncio
    async def test_shutdown_success(self, initializer, mock_client):
        """Test successful shutdown"""
        # Register mock client
        infrastructure_registry.register("mongodb_client", mock_client)

        mock_client.close = AsyncMock()

        await initializer.shutdown()

        mock_client.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_shutdown_no_client_registered(self, initializer, caplog):
        """Test shutdown when no client is registered"""
        await initializer.shutdown()

        # Should not raise exception
        assert "MongoDB connection closed" not in caplog.text

    # In test_shutdown_with_exception method, update the assertion:
    @pytest.mark.asyncio
    async def test_shutdown_with_exception(self, initializer, mock_client, caplog):
        """Test shutdown when closing connection raises exception"""
        infrastructure_registry.register("mongodb_client", mock_client)

        mock_client.close = AsyncMock(side_effect=Exception("Connection already closed"))

        await initializer.shutdown()

        # Verify error was logged (updated message)
        assert "Error during MongoDB close" in caplog.text
        assert "Connection already closed" in caplog.text
        mock_client.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_health_check_success(self, initializer, mock_client):
        """Test successful health check"""
        infrastructure_registry.register("mongodb_client", mock_client)

        mock_client.admin = AsyncMock()
        mock_client.admin.command = AsyncMock()

        result = await initializer.health_check()

        assert result["healthy"] is True
        assert "MongoDB infrastructure is healthy" in result["message"]
        assert result["database"] == initializer.config.database_name

        mock_client.admin.command.assert_called_once_with('ping')

    @pytest.mark.asyncio
    async def test_health_check_no_client(self, initializer):
        """Test health check when client is not initialized"""
        result = await initializer.health_check()

        assert result["healthy"] is False
        assert "MongoDB client not initialized" in result["message"]

    @pytest.mark.asyncio
    async def test_health_check_ping_failure(self, initializer, mock_client):
        """Test health check when ping fails"""
        infrastructure_registry.register("mongodb_client", mock_client)

        mock_client.admin = AsyncMock()
        mock_client.admin.command = AsyncMock(side_effect=Exception("Connection lost"))

        result = await initializer.health_check()

        assert result["healthy"] is False
        assert "MongoDB health check failed" in result["message"]
        assert "Connection lost" in result["error"]

    @pytest.mark.asyncio
    async def test_inheritance_from_component_initializer(self, initializer):
        """Test that DatabaseInitializer properly inherits from ComponentInitializer"""
        assert isinstance(initializer, ComponentInitializer)
        assert hasattr(initializer, 'initialize')
        assert hasattr(initializer, 'shutdown')
        assert hasattr(initializer, 'health_check')
        assert hasattr(initializer, 'initialized')

    @pytest.mark.asyncio
    async def test_registry_integration(self, initializer, mock_config, mock_client):
        """Test integration with infrastructure registry"""
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock()

            await initializer.initialize()

            # Verify registry contains the expected keys
            # Access the private _clients attribute for testing
            assert "mongodb_client" in infrastructure_registry._clients
            assert "mongodb_database" in infrastructure_registry._clients

            # Verify values are not None
            assert infrastructure_registry.get("mongodb_client") is not None
            assert infrastructure_registry.get("mongodb_database") is not None

    @pytest.mark.asyncio
    async def test_concurrent_initialization(self, initializer, mock_config):
        """Test concurrent initialization attempts"""
        # Mock client that simulates connection pooling
        mock_client = AsyncMock()
        mock_client.admin = AsyncMock()
        mock_client.admin.command = AsyncMock()

        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
            # Run multiple initializations concurrently
            tasks = [initializer.initialize() for _ in range(3)]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # All should succeed
            assert all(isinstance(r, dict) and r["success"] for r in results)

    @pytest.mark.asyncio
    async def test_reinitialization_after_failure(self, initializer, mock_config, mock_client):
        """Test reinitialization after a previous failure"""
        # First attempt: fail
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                   side_effect=Exception("First attempt failed")):
            result1 = await initializer.initialize()
            assert result1["success"] is False
            assert initializer.initialized is False

        # Second attempt: succeed
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock()
            mock_client.__getitem__.return_value = AsyncMock()

            result2 = await initializer.initialize()
            assert result2["success"] is True
            assert initializer.initialized is True


# Stress tests with explicit event loop management
@pytest.mark.stress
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

        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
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

            with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                       return_value=mock_client):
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


# Error scenario tests
class TestErrorScenarios:
    """Test error scenarios and edge cases"""

    @pytest.mark.asyncio
    async def test_initialize_with_empty_database_name(self, mock_config):
        """Test initialization with empty database name"""
        mock_config.database_name = ""
        initializer = DatabaseInitializer(config=mock_config)

        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                   side_effect=Exception("Invalid database name")):
            result = await initializer.initialize()
            assert result["success"] is False

    @pytest.mark.asyncio
    async def test_initialize_with_invalid_uri(self, mock_config):
        """Test initialization with invalid MongoDB URI"""
        mock_config.uri = "invalid://uri"
        initializer = DatabaseInitializer(config=mock_config)

        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                   side_effect=Exception("Invalid URI")):
            result = await initializer.initialize()
            assert result["success"] is False

    @pytest.mark.asyncio
    async def test_health_check_after_shutdown(self, initializer, mock_client):
        """Test health check after shutdown - client still in registry but ping fails"""
        infrastructure_registry.register("mongodb_client", mock_client)

        # Mock close method
        mock_client.close = AsyncMock()

        # First, make ping succeed
        mock_client.admin = AsyncMock()
        mock_client.admin.command = AsyncMock()

        # Shutdown
        await initializer.shutdown()
        mock_client.close.assert_called_once()

        # Now simulate that ping fails after shutdown
        mock_client.admin.command = AsyncMock(side_effect=Exception("Connection closed"))

        # Health check should fail
        result = await initializer.health_check()
        assert result["healthy"] is False
        assert "MongoDB health check failed" in result["message"]

    @pytest.mark.asyncio
    async def test_health_check_when_client_removed_from_registry(self, initializer):
        """Test health check when client is removed from registry"""
        # Don't register any client
        result = await initializer.health_check()
        assert result["healthy"] is False
        assert "MongoDB client not initialized" in result["message"]

    @pytest.mark.asyncio
    async def test_shutdown_twice(self, initializer, mock_client):
        """Test calling shutdown twice - client.close() should be called twice"""
        infrastructure_registry.register("mongodb_client", mock_client)

        mock_client.close = AsyncMock()

        # First shutdown should succeed
        await initializer.shutdown()

        # Second shutdown should also call close() again
        # (client is still in registry)
        await initializer.shutdown()

        # Client should be closed twice
        assert mock_client.close.call_count == 2

    @pytest.mark.asyncio
    async def test_shutdown_twice_with_exception_on_second(self, initializer, mock_client, caplog):
        """Test calling shutdown twice where second close raises exception"""
        infrastructure_registry.register("mongodb_client", mock_client)

        # First close succeeds, second raises exception
        mock_client.close = AsyncMock(side_effect=[None, Exception("Already closed")])

        # First shutdown should succeed
        await initializer.shutdown()

        # Second shutdown should log error
        # Don't clear caplog - we want to capture both calls
        # Just change the log level if needed
        caplog.set_level("WARNING")
        await initializer.shutdown()

        # Client should be closed twice
        assert mock_client.close.call_count == 2
        # Should log error about connection already closed (updated message)
        assert "Error during MongoDB close" in caplog.text
        assert "Already closed" in caplog.text


# Test logging
class TestLogging:
    """Test logging behavior"""

    @pytest.mark.asyncio
    async def test_logging_on_successful_init(self, initializer, mock_config, mock_client, caplog):
        """Test logging on successful initialization"""
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient', return_value=mock_client):
            mock_client.admin = AsyncMock()
            mock_client.admin.command = AsyncMock()
            mock_client.__getitem__.return_value = AsyncMock()

            caplog.set_level("INFO")
            await initializer.initialize()

            # Check for initialization logs
            assert f"Initializing MongoDB connection to {mock_config.database_name}" in caplog.text
            assert f"MongoDB connection established to '{mock_config.database_name}'" in caplog.text

    @pytest.mark.asyncio
    async def test_logging_on_failed_init(self, initializer, mock_config, caplog):
        """Test logging on failed initialization"""
        with patch('ocr_engine.config.app_bootstrap.initializers.database.AsyncMongoClient',
                   side_effect=Exception("Connection failed")):
            caplog.set_level("ERROR")
            await initializer.initialize()

            # Check for error logs
            assert "Failed to initialize MongoDB" in caplog.text
            assert "Connection failed" in caplog.text