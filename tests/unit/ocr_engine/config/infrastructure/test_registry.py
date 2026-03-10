# tests/infrastructure/test_registry.py
"""
Production-grade tests for Infrastructure Registry
"""
import threading
import time
from typing import Any, Callable
from unittest.mock import MagicMock, patch

import pytest

from ocr_engine.config.infrastructure.registry import (InfrastructureRegistry,
                                                       infrastructure_registry)

pytestmark = pytest.mark.unit


class TestInfrastructureRegistrySingleton:
    """Test singleton pattern implementation"""

    def test_singleton_instance(self):
        """Test that only one instance exists"""
        # Act
        registry1 = InfrastructureRegistry()
        registry2 = InfrastructureRegistry()
        registry3 = infrastructure_registry

        # Assert
        assert registry1 is registry2
        assert registry1 is registry3
        assert registry2 is registry3

    def test_singleton_thread_safety(self):
        """Test thread-safe singleton creation"""
        instances = []
        lock = threading.Lock()

        def create_instance():
            instance = InfrastructureRegistry()
            with lock:
                instances.append(instance)

        # Act - Create instances from multiple threads
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_instance)
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        # Assert - All references point to the same instance
        first_instance = instances[0]
        for instance in instances[1:]:
            assert instance is first_instance


class TestInfrastructureRegistryBasicOperations:
    """Test basic registry operations"""

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Clear registry before and after each test"""
        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    def test_register_and_get_client(self):
        """Test registering and retrieving a client"""
        # Arrange
        client_name = "database_client"
        mock_client = MagicMock()

        # Act
        infrastructure_registry.register(client_name, mock_client)
        retrieved_client = infrastructure_registry.get(client_name)

        # Assert
        assert retrieved_client is mock_client

    def test_get_nonexistent_client(self):
        """Test retrieving a non-existent client returns None"""
        # Act & Assert
        assert infrastructure_registry.get("nonexistent") is None

    def test_register_multiple_clients(self):
        """Test registering multiple clients"""
        # Arrange
        clients = {"db": MagicMock(), "cache": MagicMock(), "queue": MagicMock()}

        # Act
        for name, client in clients.items():
            infrastructure_registry.register(name, client)

        # Assert
        for name, expected_client in clients.items():
            assert infrastructure_registry.get(name) is expected_client

    def test_get_all_clients(self):
        """Test retrieving all registered clients"""
        # Arrange
        clients = {"service_a": MagicMock(), "service_b": MagicMock()}

        for name, client in clients.items():
            infrastructure_registry.register(name, client)

        # Act
        all_clients = infrastructure_registry.get_all()

        # Assert
        assert len(all_clients) == 2
        assert all_clients["service_a"] is clients["service_a"]
        assert all_clients["service_b"] is clients["service_b"]

    def test_clear_registry(self):
        """Test clearing all registered clients"""
        # Arrange
        infrastructure_registry.register("client1", MagicMock())
        infrastructure_registry.register("client2", MagicMock())
        infrastructure_registry.set_initialized(True)

        # Act
        infrastructure_registry.clear()

        # Assert
        assert infrastructure_registry.get("client1") is None
        assert infrastructure_registry.get("client2") is None
        assert infrastructure_registry.is_initialized() is False


class TestInfrastructureRegistryThreadSafety:
    """Test thread safety of registry operations"""

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Clear registry before and after each test"""
        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    def test_concurrent_registration(self):
        """Test concurrent registration from multiple threads"""
        # Arrange
        results = []
        lock = threading.Lock()

        def register_client(thread_id: int):
            client_name = f"client_{thread_id}"
            client = MagicMock()
            client.thread_id = thread_id

            infrastructure_registry.register(client_name, client)

            with lock:
                results.append(client_name)

        # Act
        threads = []
        for i in range(50):
            thread = threading.Thread(target=register_client, args=(i,))
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        # Assert
        all_clients = infrastructure_registry.get_all()
        assert len(all_clients) == 50

        for i in range(50):
            client_name = f"client_{i}"
            assert client_name in all_clients
            assert all_clients[client_name].thread_id == i

    def test_concurrent_get_and_register(self):
        """Test concurrent get and register operations"""
        # Arrange
        read_results = []
        write_results = []
        read_write_lock = threading.Lock()
        stop_event = threading.Event()

        def reader_thread():
            while not stop_event.is_set():
                client = infrastructure_registry.get("test_client")
                with read_write_lock:
                    read_results.append(client)
                time.sleep(0.001)

        def writer_thread():
            for i in range(20):
                client = MagicMock()
                client.id = i
                infrastructure_registry.register("test_client", client)
                with read_write_lock:
                    write_results.append(i)
                time.sleep(0.002)

        # Act
        reader = threading.Thread(target=reader_thread)
        writer = threading.Thread(target=writer_thread)

        reader.start()
        writer.start()

        writer.join()
        time.sleep(0.01)  # Let reader process a bit more
        stop_event.set()
        reader.join()

        # Assert - No crashes and last value is correct
        assert infrastructure_registry.get("test_client").id == 19

    def test_thread_safe_initialization_flag(self):
        """Test thread safety of initialization flag"""
        # Arrange
        initialization_results = []
        lock = threading.Lock()

        def toggle_initialization(thread_id: int):
            # Alternate between setting and checking
            if thread_id % 2 == 0:
                infrastructure_registry.set_initialized(True)
            else:
                is_initialized = infrastructure_registry.is_initialized()
                with lock:
                    initialization_results.append(is_initialized)

        # Act
        threads = []
        for i in range(20):
            thread = threading.Thread(target=toggle_initialization, args=(i,))
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        # Assert - No crashes and consistent state
        # The exact results depend on thread scheduling, but no crashes should occur
        assert len(initialization_results) == 10  # Half the threads were readers


class TestInfrastructureRegistryEdgeCases:
    """Test edge cases and error conditions"""

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Clear registry before and after each test"""
        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    def test_register_none_value(self):
        """Test registering None as a client"""
        # Act
        infrastructure_registry.register("null_client", None)

        # Assert
        assert infrastructure_registry.get("null_client") is None

    def test_register_empty_string_name(self):
        """Test registering with empty string name"""
        # Act
        infrastructure_registry.register("", MagicMock())

        # Assert
        assert infrastructure_registry.get("") is not None

    def test_overwrite_existing_client(self):
        """Test overwriting an existing client registration"""
        # Arrange
        old_client = MagicMock()
        new_client = MagicMock()

        infrastructure_registry.register("shared_client", old_client)

        # Act
        infrastructure_registry.register("shared_client", new_client)

        # Assert
        assert infrastructure_registry.get("shared_client") is new_client
        assert infrastructure_registry.get("shared_client") is not old_client

    def test_get_all_returns_copy(self):
        """Test that get_all returns a copy, not the original dict"""
        # Arrange
        infrastructure_registry.register("client1", MagicMock())

        # Act
        clients_copy = infrastructure_registry.get_all()
        clients_copy["new_client"] = MagicMock()  # Modify the copy

        # Assert - Original registry should not be affected
        assert "new_client" not in infrastructure_registry.get_all()
        assert len(infrastructure_registry.get_all()) == 1


class TestInfrastructureRegistryInitialization:
    """Test initialization state management"""

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Clear registry before and after each test"""
        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    def test_initialization_state_default(self):
        """Test default initialization state"""
        # Assert
        assert infrastructure_registry.is_initialized() is False

    def test_set_initialization_state(self):
        """Test setting and checking initialization state"""
        # Act & Assert - Set to True
        infrastructure_registry.set_initialized(True)
        assert infrastructure_registry.is_initialized() is True

        # Act & Assert - Set to False
        infrastructure_registry.set_initialized(False)
        assert infrastructure_registry.is_initialized() is False

        # Act & Assert - Default parameter
        infrastructure_registry.set_initialized()
        assert infrastructure_registry.is_initialized() is True

    def test_clear_resets_initialization(self):
        """Test that clear() resets initialization state"""
        # Arrange
        infrastructure_registry.set_initialized(True)

        # Act
        infrastructure_registry.clear()

        # Assert
        assert infrastructure_registry.is_initialized() is False


class TestInfrastructureRegistryIntegration:
    """Test integration with actual client objects"""

    class DatabaseClient:
        """Mock database client for testing"""

        def __init__(self, connection_string: str):
            self.connection_string = connection_string
            self.connected = False

        def connect(self):
            self.connected = True

        def disconnect(self):
            self.connected = False

    class CacheClient:
        """Mock cache client for testing"""

        def __init__(self, host: str, port: int):
            self.host = host
            self.port = port
            self._cache = {}

        def set(self, key: str, value: Any):
            self._cache[key] = value

        def get(self, key: str) -> Any:
            return self._cache.get(key)

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Clear registry before and after each test"""
        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    def test_register_real_clients(self):
        """Test registering actual client instances"""
        # Arrange
        db_client = self.DatabaseClient("postgresql://localhost:5432/mydb")
        cache_client = self.CacheClient("localhost", 6379)

        # Act
        infrastructure_registry.register("database", db_client)
        infrastructure_registry.register("cache", cache_client)

        # Assert
        retrieved_db = infrastructure_registry.get("database")
        retrieved_cache = infrastructure_registry.get("cache")

        assert retrieved_db is db_client
        assert retrieved_cache is cache_client
        assert retrieved_db.connection_string == "postgresql://localhost:5432/mydb"
        assert retrieved_cache.host == "localhost"

    def test_client_interaction_through_registry(self):
        """Test interacting with clients through registry"""
        # Arrange
        cache_client = self.CacheClient("localhost", 6379)
        infrastructure_registry.register("cache", cache_client)

        # Act
        retrieved_cache = infrastructure_registry.get("cache")
        retrieved_cache.set("user:1", {"name": "John", "age": 30})

        # Assert
        assert cache_client.get("user:1") == {"name": "John", "age": 30}


class TestInfrastructureRegistryPerformance:
    """Test registry performance characteristics"""

    @pytest.fixture(autouse=True)
    def setup_teardown(self):
        """Clear registry before and after each test"""
        infrastructure_registry.clear()
        yield
        infrastructure_registry.clear()

    def test_registration_performance(self):
        """Test performance of registering many clients"""
        # Arrange
        num_clients = 1000

        # Act & Measure
        start_time = time.time()

        for i in range(num_clients):
            infrastructure_registry.register(f"client_{i}", MagicMock())

        end_time = time.time()

        # Assert
        assert len(infrastructure_registry.get_all()) == num_clients

        # Performance check (should complete in reasonable time)
        elapsed_time = end_time - start_time
        assert (
            elapsed_time < 1.0
        ), f"Registration of {num_clients} clients took {elapsed_time}s"

    def test_concurrent_performance(self):
        """Test performance under concurrent load"""
        # Arrange
        num_threads = 100
        operations_per_thread = 100
        completed_operations = []
        lock = threading.Lock()

        def perform_operations(thread_id: int):
            for i in range(operations_per_thread):
                # Mix of operations
                if i % 3 == 0:
                    infrastructure_registry.register(
                        f"client_{thread_id}_{i}", MagicMock()
                    )
                elif i % 3 == 1:
                    infrastructure_registry.get(f"client_{thread_id}_{i}")
                else:
                    infrastructure_registry.is_initialized()

            with lock:
                completed_operations.append(thread_id)

        # Act & Measure
        start_time = time.time()

        threads = []
        for i in range(num_threads):
            thread = threading.Thread(target=perform_operations, args=(i,))
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        end_time = time.time()

        # Assert
        assert len(completed_operations) == num_threads

        # Performance check
        elapsed_time = end_time - start_time
        total_operations = num_threads * operations_per_thread
        assert elapsed_time < 5.0, f"{total_operations} operations took {elapsed_time}s"
