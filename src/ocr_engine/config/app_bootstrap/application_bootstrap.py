# bootstrap/__init__.py
import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, List, Tuple

from ocr_engine.config.app_bootstrap.initializers.cache import CacheInitializer
from ocr_engine.config.app_bootstrap.initializers.database import \
    DatabaseInitializer
from ocr_engine.config.app_bootstrap.initializers.monitoring import \
    MonitoringInitializer
from ocr_engine.config.app_bootstrap.initializers.ocr import OCRInitializer
from ocr_engine.config.app_bootstrap.initializers.storage import \
    StorageInitializer
from ocr_engine.config.infrastructure.registry import infrastructure_registry

from .base import ComponentInitializer

logger = logging.getLogger(__name__)


class ApplicationBootstrap:
    """Orchestrates INFRASTRUCTURE startup ONLY - no business services"""

    def __init__(self, config):
        self.config = config
        self.initializers: List[Tuple[str, ComponentInitializer]] = []
        self.initialized = False
        self.start_time = None
        self.results = {
            "success": False,
            "timestamp": None,
            "environment": config.environment.value,
            "components": {},
            "errors": [],
            "warnings": [],
            "startup_time_ms": 0,
        }

        # Clear registry before starting
        infrastructure_registry.clear()

        # Register INFRASTRUCTURE initializers ONLY
        self._register_initializers()

    def _register_initializers(self):
        """Register INFRASTRUCTURE initializers ONLY"""
        # Order matters - dependencies first
        self.initializers = [
            ("monitoring", MonitoringInitializer(self.config.monitoring)),
            ("database", DatabaseInitializer(self.config.database)),
            ("cache", CacheInitializer(self.config.cache)),
            ("storage", StorageInitializer(self.config.storage)),
            ("ocr", OCRInitializer(self.config.ocr)),
        ]

    async def initialize(self) -> Dict[str, Any]:
        """Initialize ALL INFRASTRUCTURE components ONLY"""
        self.start_time = datetime.now()
        logger.info(
            f"Starting INFRASTRUCTURE bootstrap for {self.config.environment.value}"
        )

        try:
            initialization_tasks = []

            # Initialize INFRASTRUCTURE components
            for name, initializer in self.initializers:
                task = self._initialize_component(name, initializer)
                initialization_tasks.append(task)

            # Wait for all initializations
            component_results = await asyncio.gather(
                *initialization_tasks, return_exceptions=True
            )

            # Process results
            for (name, _), result in zip(self.initializers, component_results):
                if isinstance(result, Exception):
                    self.results["errors"].append(f"{name}: {str(result)}")
                    self.results["components"][name] = {
                        "success": False,
                        "error": str(result),
                    }
                else:
                    self.results["components"][name] = result

                    if not result.get("success"):
                        self.results["errors"].append(
                            f"{name} initialization failed: {result.get('message')}"
                        )
                    elif result.get("warnings"):
                        self.results["warnings"].extend(result.get("warnings", []))

            # Determine overall success
            has_critical_errors = any(
                "database" in error.lower()
                or "storage" in error.lower()
                or "ocr" in error.lower()
                for error in self.results["errors"]
            )

            if has_critical_errors and self.config.environment == "production":
                self.results["success"] = False
                logger.critical("Critical infrastructure failed to initialize")
            else:
                self.results["success"] = len(self.results["errors"]) == 0
                self.initialized = self.results["success"]

            # Mark registry as initialized
            if self.initialized:
                infrastructure_registry.set_initialized(True)

            # Calculate startup time
            end_time = datetime.now()
            startup_time = (end_time - self.start_time).total_seconds() * 1000
            self.results["startup_time_ms"] = round(startup_time, 2)
            self.results["timestamp"] = end_time.isoformat()

            if self.initialized:
                logger.info(
                    f"INFRASTRUCTURE bootstrap completed in {startup_time:.2f}ms"
                )
                logger.info(
                    f"Infrastructure ready: {list(self.results['components'].keys())}"
                )
            else:
                logger.error(
                    f"INFRASTRUCTURE bootstrap failed: {self.results['errors']}"
                )

        except Exception as e:
            logger.critical(
                f"INFRASTRUCTURE bootstrap process failed: {str(e)}", exc_info=True
            )
            self.results["errors"].append(f"Bootstrap process error: {str(e)}")
            self.results["success"] = False

        return self.results

    async def _initialize_component(
        self, name: str, initializer: ComponentInitializer
    ) -> Dict[str, Any]:
        """Initialize a single INFRASTRUCTURE component"""
        try:
            logger.info(f"Initializing infrastructure: {name}...")
            result = await initializer.initialize()

            if result.get("success"):
                logger.info(f"Infrastructure {name} initialized")
            else:
                logger.error(f"Infrastructure {name} failed: {result.get('message')}")

            return result

        except Exception as e:
            logger.error(
                f"Unexpected error initializing infrastructure {name}: {str(e)}",
                exc_info=True,
            )
            return {
                "success": False,
                "message": f"Unexpected error: {str(e)}",
                "error": str(e),
            }

    async def shutdown(self):
        """Gracefully shutdown ALL INFRASTRUCTURE components"""
        logger.info("Shutting down INFRASTRUCTURE...")

        # Shutdown in reverse order
        for name, initializer in reversed(self.initializers):
            try:
                logger.info(f"Shutting down infrastructure: {name}...")
                await initializer.shutdown()
                logger.info(f"Infrastructure {name} shutdown completed")
            except Exception as e:
                logger.error(f"Failed to shutdown infrastructure {name}: {str(e)}")

        # Clear registry
        infrastructure_registry.clear()

        logger.info("INFRASTRUCTURE shutdown complete")

    async def health_check(self) -> Dict[str, Any]:
        """Perform health check on INFRASTRUCTURE ONLY"""
        health_results = {
            "overall": "healthy",
            "timestamp": datetime.now().isoformat(),
            "infrastructure": {},
            "errors": [],
        }

        for name, initializer in self.initializers:
            try:
                component_health = await initializer.health_check()
                health_results["infrastructure"][name] = component_health

                if not component_health.get("healthy", False):
                    health_results["errors"].append(
                        f"{name}: {component_health.get('message')}"
                    )

            except Exception as e:
                health_results["infrastructure"][name] = {
                    "healthy": False,
                    "message": f"Health check failed: {str(e)}",
                }
                health_results["errors"].append(f"{name}: Health check error")

        # Determine overall health
        if any(
            not comp.get("healthy", False)
            for comp in health_results["infrastructure"].values()
        ):
            health_results["overall"] = "degraded"

        if health_results["errors"]:
            health_results["overall"] = "unhealthy"

        return health_results
