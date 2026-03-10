# bootstrap/base.py
import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class ComponentInitializer(ABC):
    """Base interface for all component initializers"""

    def __init__(self, config: Any):
        self.config = config
        self.initialized = False
        self.service_instance = None  # Store the initialized service

    @abstractmethod
    async def initialize(self) -> Dict[str, Any]:
        """Initialize the component and return service instance"""
        pass

    @abstractmethod
    async def shutdown(self):
        """Shutdown the component"""
        pass

    @abstractmethod
    async def health_check(self) -> Dict[str, Any]:
        """Check component health"""
        pass

    def get_service(self):
        """Get the initialized service instance"""
        if not self.initialized:
            raise RuntimeError(f"{self.__class__.__name__} not initialized")
        return self.service_instance
