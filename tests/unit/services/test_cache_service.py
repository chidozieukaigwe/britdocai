# tests/unit/services/test_cache_service.py
import pytest
import asyncio
import pickle
import json
from unittest.mock import AsyncMock, Mock, patch, MagicMock
from pathlib import Path
import pandas as pd
import numpy as np
import tempfile
import os

from services.cache import CacheService


pytestmark = pytest.mark.unit

class TestCacheService:
    """Production-grade tests for CacheService authentication layer"""

    @pytest.fixture
    def mock_redis_client(self):
        """Mock Redis client"""
        client = AsyncMock()
        client.get = AsyncMock()
        client.setex = AsyncMock()
        client.delete = AsyncMock()
        client.incrby = AsyncMock()
        client.exists = AsyncMock()
        client.ttl = AsyncMock()
        client.scan = AsyncMock()
        return client

    @pytest.fixture
    def mock_redis_config(self):
        """Mock Redis config"""
        return {
            "key_prefix": "ocr_mvp:",
            "default_ttl": 3600
        }

    @pytest.fixture
    def mock_infrastructure_registry(self, mock_redis_client, mock_redis_config):
        """Mock infrastructure registry"""
        registry = Mock()
        registry.get = Mock(side_effect=lambda key: {
            "redis_client": mock_redis_client,
            "redis_config": mock_redis_config
        }.get(key))
        return registry

    @pytest.fixture
    def cache_service(self, mock_infrastructure_registry):
        """Create CacheService instance with mocked dependencies"""
        with patch('services.cache.infrastructure_registry', mock_infrastructure_registry):
            service = CacheService()
            # Reset global cache disabled flag
            CacheService._global_cache_disabled = False
            return service

    @pytest.fixture
    def test_data(self):
        """Test data for various cache operations"""
        return {
            "simple_dict": {"key1": "value1", "key2": 123},
            "complex_dict": {
                "nested": {"a": 1, "b": [1, 2, 3]},
                "timestamp": "2024-01-01T00:00:00",
                "active": True
            },
            "list_data": [1, 2, 3, {"nested": "value"}],
            "bytes_data": b"binary_data_here",
            "dataframe": pd.DataFrame({
                'A': [1, 2, 3],
                'B': ['a', 'b', 'c']
            }),
            "file_path": "/tmp/test_file.txt",
            "none_value": None,
        }

    # ============ UNIT TESTS FOR BASIC CACHE OPERATIONS ============

    @pytest.mark.asyncio
    async def test_get_cache_disabled(self, cache_service):
        """Test get operation when caching is globally disabled"""
        CacheService.disable_caching()
        result = await cache_service.get("test_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_with_none_value(self, cache_service, mock_redis_client):
        """Test get operation when Redis returns None"""
        mock_redis_client.get.return_value = None
        result = await cache_service.get("test_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_bytes_data(self, cache_service, mock_redis_client):
        """Test get operation with bytes data"""
        test_bytes = b"test_bytes_data"
        mock_redis_client.get.return_value = test_bytes
        result = await cache_service.get("test_key")
        assert result == test_bytes

    @pytest.mark.asyncio
    async def test_get_pickled_data(self, cache_service, mock_redis_client):
        """Test get operation with pickled data"""
        test_data = {"complex": "object", "with": ["list", "data"]}
        pickled_data = pickle.dumps(test_data)
        mock_redis_client.get.return_value = pickled_data
        result = await cache_service.get("test_key")
        assert result == test_data

    @pytest.mark.asyncio
    async def test_get_json_data(self, cache_service, mock_redis_client):
        """Test get operation with JSON data"""
        test_data = {"simple": "json", "number": 42}
        json_data = json.dumps(test_data)
        mock_redis_client.get.return_value = json_data
        result = await cache_service.get("test_key")
        assert result == test_data

    @pytest.mark.asyncio
    async def test_get_redis_exception(self, cache_service, mock_redis_client):
        """Test get operation when Redis raises exception"""
        mock_redis_client.get.side_effect = Exception("Redis connection error")
        result = await cache_service.get("test_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_set_cache_disabled(self, cache_service):
        """Test set operation when caching is globally disabled"""
        CacheService.disable_caching()
        result = await cache_service.set("test_key", "value")
        assert result is False

    @pytest.mark.asyncio
    async def test_set_bytes_data(self, cache_service, mock_redis_client):
        """Test set operation with bytes data"""
        test_bytes = b"binary_data"
        mock_redis_client.setex.return_value = True
        result = await cache_service.set("test_key", test_bytes, ttl=60)
        assert result is True
        mock_redis_client.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_set_json_serializable(self, cache_service, mock_redis_client):
        """Test set operation with JSON serializable data"""
        test_data = {"key": "value", "number": 123}
        mock_redis_client.setex.return_value = True
        result = await cache_service.set("test_key", test_data, ttl=60)
        assert result is True
        mock_redis_client.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_set_complex_object(self, cache_service, mock_redis_client):
        """Test set operation with complex object (requires pickling)"""
        test_data = object()  # Non-serializable object
        mock_redis_client.setex.return_value = True
        result = await cache_service.set("test_key", test_data, ttl=60)
        assert result is True
        mock_redis_client.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_set_with_custom_ttl(self, cache_service, mock_redis_client):
        """Test set operation with custom TTL values"""
        mock_redis_client.setex.return_value = True

        # Test with specific TTL
        result = await cache_service.set("test_key", "value", ttl=120)
        assert result is True

        # Test with TTL=0 (no expiration)
        result = await cache_service.set("test_key", "value", ttl=0)
        assert result is True

        # Test with None TTL (should use default)
        result = await cache_service.set("test_key", "value", ttl=None)
        assert result is True

    @pytest.mark.asyncio
    async def test_set_serialization_failure(self, cache_service):
        """Test set operation when serialization fails"""

        # Create an object that cannot be pickled
        class Unpicklable:
            def __reduce__(self):
                raise TypeError("Cannot pickle")

        result = await cache_service.set("test_key", Unpicklable())
        assert result is False

    @pytest.mark.asyncio
    async def test_delete_cache_disabled(self, cache_service):
        """Test delete operation when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.delete("test_key")
        assert result is False

    @pytest.mark.asyncio
    async def test_delete_success(self, cache_service, mock_redis_client):
        """Test successful delete operation"""
        mock_redis_client.delete.return_value = 1
        result = await cache_service.delete("test_key")
        assert result is True

    @pytest.mark.asyncio
    async def test_delete_not_found(self, cache_service, mock_redis_client):
        """Test delete operation when key doesn't exist"""
        mock_redis_client.delete.return_value = 0
        result = await cache_service.delete("test_key")
        assert result is False

    # ============ UNIT TESTS FOR NAMESPACE OPERATIONS ============

    @pytest.mark.asyncio
    async def test_generate_namespace_key(self, cache_service):
        """Test namespace key generation"""
        key = cache_service._generate_namespace_key("pdf_images", "abc123")
        assert key == "ocr_mvp:cache:pdf_images:abc123"

    @pytest.mark.asyncio
    async def test_get_from_namespace_cache_disabled(self, cache_service):
        """Test get_from_namespace when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.get_from_namespace("test_ns", "source")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_from_namespace_not_found(self, cache_service, mock_redis_client):
        """Test get_from_namespace when data is not cached"""
        mock_redis_client.get.return_value = None
        result = await cache_service.get_from_namespace("test_ns", "source")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_from_namespace_success(self, cache_service, mock_redis_client):
        """Test successful get_from_namespace"""
        test_data = {"cached": "data"}
        pickled_data = pickle.dumps(test_data)
        mock_redis_client.get.return_value = pickled_data
        result = await cache_service.get_from_namespace("test_ns", "source")
        assert result == test_data

    @pytest.mark.asyncio
    async def test_set_in_namespace_cache_disabled(self, cache_service):
        """Test set_in_namespace when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.set_in_namespace("test_ns", "source", {"data": "test"})
        assert result is False

    @pytest.mark.asyncio
    async def test_set_in_namespace_success(self, cache_service, mock_redis_client):
        """Test successful set_in_namespace"""
        mock_redis_client.setex.return_value = True
        test_data = {"test": "data"}
        result = await cache_service.set_in_namespace(
            "test_ns",
            "source",
            test_data,
            ttl_days=7
        )
        assert result is True
        mock_redis_client.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_set_in_namespace_pickle_failure(self, cache_service):
        """Test set_in_namespace when pickling fails"""

        # Create an object that cannot be pickled
        class Unpicklable:
            def __reduce__(self):
                raise TypeError("Cannot pickle")

        result = await cache_service.set_in_namespace("test_ns", "source", Unpicklable())
        assert result is False

    @pytest.mark.asyncio
    async def test_delete_from_namespace(self, cache_service, mock_redis_client):
        """Test delete_from_namespace"""
        mock_redis_client.delete.return_value = 1
        result = await cache_service.delete_from_namespace("test_ns", "source")
        assert result is True

    @pytest.mark.asyncio
    async def test_clear_namespace(self, cache_service, mock_redis_client):
        """Test clear_namespace operation"""
        # Mock SCAN to return some keys
        mock_redis_client.scan.side_effect = [
            (0, ["key1", "key2"]),  # First iteration
            (0, [])  # Second iteration (cursor=0)
        ]
        mock_redis_client.delete.return_value = 2

        result = await cache_service.clear_namespace("test_ns")
        assert result == 2

    @pytest.mark.asyncio
    async def test_get_namespace_stats_cache_disabled(self, cache_service):
        """Test get_namespace_stats when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.get_namespace_stats("test_ns")
        assert result["status"] == "disabled"

    @pytest.mark.asyncio
    async def test_get_namespace_stats_success(self, cache_service, mock_redis_client):
        """Test successful get_namespace_stats"""
        # Mock SCAN and GET operations
        mock_redis_client.scan.side_effect = [
            (0, ["key1", "key2"]),
            (0, [])
        ]
        mock_redis_client.get.side_effect = [b"data1", b"data123"]

        result = await cache_service.get_namespace_stats("test_ns")

        assert result["status"] == "active"
        assert result["namespace"] == "test_ns"
        assert result["entry_count"] == 2
        assert result["approximate_size_bytes"] == len(b"data1") + len(b"data123")

    # ============ UNIT TESTS FOR HASH GENERATION ============

    def test_generate_hash_string(self, cache_service):
        """Test hash generation for strings"""
        hash1 = cache_service._generate_hash("test_string")
        hash2 = cache_service._generate_hash("test_string")
        hash3 = cache_service._generate_hash("different_string")

        assert hash1 == hash2  # Same input should produce same hash
        assert hash1 != hash3  # Different input should produce different hash
        assert len(hash1) == 64  # SHA-256 produces 64 hex chars

    def test_generate_hash_file_path(self, cache_service):
        """Test hash generation for file paths"""
        with tempfile.NamedTemporaryFile(mode='w', delete=False) as f:
            f.write("test content")
            temp_file = f.name

        try:
            hash1 = cache_service._generate_hash(temp_file)
            hash2 = cache_service._generate_hash(temp_file)

            assert hash1 == hash2  # Same file should produce same hash

            # Modify file content
            with open(temp_file, 'w') as f:
                f.write("different content")

            hash3 = cache_service._generate_hash(temp_file)
            assert hash1 != hash3  # Different content should produce different hash
        finally:
            os.unlink(temp_file)

    def test_generate_hash_dataframe(self, cache_service):
        """Test hash generation for pandas DataFrames"""
        df1 = pd.DataFrame({'A': [1, 2, 3], 'B': ['a', 'b', 'c']})
        df2 = pd.DataFrame({'A': [1, 2, 3], 'B': ['a', 'b', 'c']})
        df3 = pd.DataFrame({'A': [1, 2, 4], 'B': ['a', 'b', 'c']})  # Different content

        hash1 = cache_service._generate_hash(df1)
        hash2 = cache_service._generate_hash(df2)
        hash3 = cache_service._generate_hash(df3)

        assert hash1 == hash2  # Same data should produce same hash
        assert hash1 != hash3  # Different data should produce different hash

    def test_generate_hash_bytes(self, cache_service):
        """Test hash generation for bytes"""
        hash1 = cache_service._generate_hash(b"test_bytes")
        hash2 = cache_service._generate_hash(b"test_bytes")
        hash3 = cache_service._generate_hash(b"different_bytes")

        assert hash1 == hash2
        assert hash1 != hash3

    def test_generate_hash_complex_object(self, cache_service):
        """Test hash generation for complex objects"""
        obj1 = {"nested": {"list": [1, 2, 3]}}
        obj2 = {"nested": {"list": [1, 2, 3]}}
        obj3 = {"nested": {"list": [1, 2, 4]}}  # Different

        hash1 = cache_service._generate_hash(obj1)
        hash2 = cache_service._generate_hash(obj2)
        hash3 = cache_service._generate_hash(obj3)

        assert hash1 == hash2
        assert hash1 != hash3

    # ============ UNIT TESTS FOR SPECIFIC CACHE TYPES ============

    @pytest.mark.asyncio
    async def test_cache_images(self, cache_service, mock_redis_client):
        """Test cache_images method"""
        mock_redis_client.setex.return_value = True
        pdf_path = "/path/to/test.pdf"
        image_paths = ["image1.jpg", "image2.jpg", "image3.jpg"]

        result = await cache_service.cache_images(pdf_path, image_paths, ttl_days=7)
        assert result is True
        mock_redis_client.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_cached_images(self, cache_service, mock_redis_client):
        """Test get_cached_images method"""
        test_images = ["image1.jpg", "image2.jpg"]
        pickled_data = pickle.dumps(test_images)
        mock_redis_client.get.return_value = pickled_data

        result = await cache_service.get_cached_images("/path/to/test.pdf")
        assert result == test_images

    @pytest.mark.asyncio
    async def test_delete_cached_images(self, cache_service, mock_redis_client):
        """Test delete_cached_images method"""
        mock_redis_client.delete.return_value = 1

        result = await cache_service.delete_cached_images("/path/to/test.pdf")
        assert result is True

    # ============ UNIT TESTS FOR UTILITY METHODS ============

    @pytest.mark.asyncio
    async def test_increment_cache_disabled(self, cache_service):
        """Test increment when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.increment("counter_key")
        assert result == 0

    @pytest.mark.asyncio
    async def test_increment_success(self, cache_service, mock_redis_client):
        """Test successful increment operation"""
        mock_redis_client.incrby.return_value = 5
        result = await cache_service.increment("counter_key", 3)
        assert result == 5

    @pytest.mark.asyncio
    async def test_increment_redis_exception(self, cache_service, mock_redis_client):
        """Test increment when Redis raises exception"""
        mock_redis_client.incrby.side_effect = Exception("Redis error")
        result = await cache_service.increment("counter_key")
        assert result == 0

    @pytest.mark.asyncio
    async def test_exists_cache_disabled(self, cache_service):
        """Test exists when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.exists("test_key")
        assert result is False

    @pytest.mark.asyncio
    async def test_exists_success(self, cache_service, mock_redis_client):
        """Test exists operation"""
        mock_redis_client.exists.return_value = 1
        result = await cache_service.exists("test_key")
        assert result is True

    @pytest.mark.asyncio
    async def test_get_ttl_cache_disabled(self, cache_service):
        """Test get_ttl when caching is disabled"""
        CacheService.disable_caching()
        result = await cache_service.get_ttl("test_key")
        assert result is None

    @pytest.mark.asyncio
    async def test_get_ttl_success(self, cache_service, mock_redis_client):
        """Test get_ttl operation"""
        mock_redis_client.ttl.return_value = 3600
        result = await cache_service.get_ttl("test_key")
        assert result == 3600

    @pytest.mark.asyncio
    async def test_get_ttl_expired(self, cache_service, mock_redis_client):
        """Test get_ttl for expired key"""
        mock_redis_client.ttl.return_value = -1
        result = await cache_service.get_ttl("test_key")
        assert result is None

    # ============ UNIT TESTS FOR HEALTH CHECK ============

    @pytest.mark.asyncio
    async def test_health_check_success(self, cache_service, mock_redis_client):
        """Test health check when all operations succeed"""
        # Mock all required operations
        mock_redis_client.setex.return_value = True
        mock_redis_client.get.side_effect = [
            json.dumps({"test": "data", "timestamp": "now"}),  # Basic get
            pickle.dumps(["image1.jpg", "image2.jpg"])  # Namespace get
        ]
        mock_redis_client.delete.return_value = 1

        result = await cache_service.health_check()

        assert result["healthy"] is True
        assert "Cache business operations healthy" in result["message"]
        assert result["basic_cache_working"] is True
        assert result["namespace_cache_working"] is True
        assert result["global_cache_enabled"] is True

    @pytest.mark.asyncio
    async def test_health_check_failure(self, cache_service, mock_redis_client):
        """Test health check when operations fail"""
        # Mock setex to raise an exception (will be caught and return False)
        mock_redis_client.setex.side_effect = Exception("Redis error")

        # IMPORTANT: Mock get to return a valid JSON string or None
        # When set fails, get is still called with the test key
        mock_redis_client.get.return_value = None

        # Mock delete to return a number (not AsyncMock)
        mock_redis_client.delete.return_value = 0

        result = await cache_service.health_check()

        # The health check should complete
        assert "healthy" in result
        assert "operations_tested" in result
        # basic_cache_working should be False since set failed
        assert result["basic_cache_working"] is False

    @pytest.mark.asyncio
    async def test_health_check_cache_disabled(self, cache_service):
        """Test health check when caching is disabled"""
        CacheService.disable_caching()

        result = await cache_service.health_check()

        assert result["global_cache_enabled"] is False
        # When cache is disabled, health check should still return a result
        assert "healthy" in result

    # ============ INTEGRATION-STYLE TESTS ============

    @pytest.mark.asyncio
    async def test_end_to_end_cache_workflow(self, cache_service, mock_redis_client):
        """Test complete cache workflow"""
        # Setup
        test_key = "workflow_test"
        test_data = {"step": 1, "status": "processing", "data": [1, 2, 3]}

        # Step 1: Set data
        mock_redis_client.setex.return_value = True
        set_result = await cache_service.set(test_key, test_data, ttl=60)
        assert set_result is True

        # Step 2: Get data
        mock_redis_client.get.return_value = json.dumps(test_data)
        get_result = await cache_service.get(test_key)
        assert get_result == test_data

        # Step 3: Check exists
        mock_redis_client.exists.return_value = 1
        exists_result = await cache_service.exists(test_key)
        assert exists_result is True

        # Step 4: Get TTL
        mock_redis_client.ttl.return_value = 59
        ttl_result = await cache_service.get_ttl(test_key)
        assert ttl_result == 59

        # Step 5: Increment counter
        mock_redis_client.incrby.return_value = 1
        inc_result = await cache_service.increment(f"{test_key}_counter")
        assert inc_result == 1

        # Step 6: Delete
        mock_redis_client.delete.return_value = 1
        delete_result = await cache_service.delete(test_key)
        assert delete_result is True

    @pytest.mark.asyncio
    async def test_namespace_cache_consistency(self, cache_service, mock_redis_client):
        """Test that namespace caching maintains consistency"""
        namespace = "consistency_test"
        source_data = "identical_source"

        # Store data in namespace
        test_data = {"id": 123, "processed": True}
        mock_redis_client.setex.return_value = True
        set_result = await cache_service.set_in_namespace(
            namespace, source_data, test_data
        )
        assert set_result is True

        # Retrieve same data
        mock_redis_client.get.return_value = pickle.dumps(test_data)
        get_result = await cache_service.get_from_namespace(namespace, source_data)
        assert get_result == test_data

        # Different source should not retrieve data
        mock_redis_client.get.return_value = None
        different_result = await cache_service.get_from_namespace(
            namespace, "different_source"
        )
        assert different_result is None

    # ============ ERROR HANDLING AND EDGE CASES ============

    @pytest.mark.asyncio
    async def test_retry_mechanism_namespace_operations(self, cache_service, mock_redis_client):
        """Test that namespace operations retry on failure"""
        # First call fails, second succeeds
        mock_redis_client.get.side_effect = [
            Exception("First attempt failed"),
            pickle.dumps({"data": "retry_success"})
        ]

        result = await cache_service.get_from_namespace("test_ns", "source")
        assert result == {"data": "retry_success"}
        assert mock_redis_client.get.call_count == 2

    def test_make_key_with_prefix(self, cache_service):
        """Test key prefixing"""
        key = cache_service._make_key("test_key")
        assert key == "ocr_mvp:test_key"

    @pytest.mark.asyncio
    async def test_global_cache_toggle(self, cache_service):
        """Test global cache enable/disable functionality"""
        # Initially enabled
        assert CacheService._global_cache_disabled is False

        # Disable
        CacheService.disable_caching()
        assert CacheService._global_cache_disabled is True

        # Enable
        CacheService.enable_caching()
        assert CacheService._global_cache_disabled is False

    @pytest.mark.asyncio
    async def test_concurrent_cache_operations(self, cache_service, mock_redis_client):
        """Test that cache operations can handle concurrent access"""
        # Simulate concurrent operations
        mock_redis_client.setex.return_value = True
        mock_redis_client.get.return_value = json.dumps({"test": "data"})
        mock_redis_client.delete.return_value = 1

        # Create multiple concurrent operations
        tasks = [
            cache_service.set(f"key_{i}", {"data": i}, ttl=60)
            for i in range(10)
        ]

        results = await asyncio.gather(*tasks)
        assert all(results)  # All should succeed


# ============ CONFIGURATION TESTS ============

class TestCacheServiceConfiguration:
    """Tests for CacheService configuration and initialization"""

    def test_init_without_redis(self):
        """Test initialization without Redis configuration"""
        with patch('services.cache.infrastructure_registry') as mock_registry:
            mock_registry.get.return_value = None

            with pytest.raises(RuntimeError, match="Redis not initialized"):
                CacheService()

    def test_init_with_partial_config(self):
        """Test initialization with partial Redis configuration"""
        with patch('services.cache.infrastructure_registry') as mock_registry:
            # Only client, no config
            mock_registry.get.side_effect = lambda key: {
                "redis_client": AsyncMock(),
                "redis_config": None
            }.get(key)

            with pytest.raises(RuntimeError, match="Redis not initialized"):
                CacheService()

    def test_custom_config_values(self):
        """Test initialization with custom configuration values"""
        with patch('services.cache.infrastructure_registry') as mock_registry:
            custom_config = {
                "key_prefix": "custom_prefix:",
                "default_ttl": 7200
            }

            mock_registry.get.side_effect = lambda key: {
                "redis_client": AsyncMock(),
                "redis_config": custom_config
            }.get(key)

            service = CacheService()
            assert service.key_prefix == "custom_prefix:"
            assert service.default_ttl == 7200