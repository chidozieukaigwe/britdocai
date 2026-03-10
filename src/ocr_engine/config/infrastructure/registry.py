# infrastructure/registry.py
"""
Infrastructure Registry - Single source of truth for infrastructure clients
"""
import threading
from typing import Any, Dict, Optional


class InfrastructureRegistry:
    """Thread-safe registry for infrastructure clients"""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._clients = {}
                    cls._instance._initialized = False
        return cls._instance

    def register(self, name: str, client: Any):
        """Register an infrastructure client"""
        with self._lock:
            self._clients[name] = client

    def get(self, name: str) -> Optional[Any]:
        """Get an infrastructure client"""
        with self._lock:
            return self._clients.get(name)

    def get_all(self) -> Dict[str, Any]:
        """Get all registered clients"""
        with self._lock:
            return self._clients.copy()

    def set_initialized(self, value: bool = True):
        """Mark registry as initialized"""
        with self._lock:
            self._initialized = value

    def is_initialized(self) -> bool:
        """Check if registry is initialized"""
        with self._lock:
            return self._initialized

    def clear(self):
        """Clear all registered clients"""
        with self._lock:
            self._clients.clear()
            self._initialized = False

    def deregister(self, name: str) -> Optional[Any]:
        """Remove an infrastructure client from registry"""
        with self._lock:
            return self._clients.pop(name, None)


# Global registry instance
infrastructure_registry = InfrastructureRegistry()
