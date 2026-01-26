# ocr_engine/config/app_bootstrap/initializers/spacy_model.py
"""
SpaCy Model Management Infrastructure Initializer

Critical infrastructure component responsible for:
1. Initializing the SpaCy model manager
2. Pre-loading/warming up essential NLP models
3. Verifying model availability and compatibility
4. Ensuring SpaCy functionality is ready at runtime
"""

import asyncio
import logging
from typing import Dict, Any, List
from datetime import datetime

from ocr_engine.config.app_bootstrap.base import ComponentInitializer
from ocr_engine.model_manager.spacy_model_manager import SpacyModelManager
from ocr_engine.model_manager.spacy_model_warm_up_service import SpacyModelWarmupService
from ocr_engine.config.infrastructure.registry import infrastructure_registry

logger = logging.getLogger(__name__)


class SpacyModelInitializer(ComponentInitializer):
    """Critical infrastructure initializer for SpaCy NLP model management"""

    def __init__(self, config):
        """
        Initialize SpaCy model management component

        Args:
            config: Configuration object with spacy_model settings
                   Expected structure:
                   {
                       'enabled': bool,
                       'warmup_models': List[str],
                       'max_memory_mb': int,
                       'max_cached_models': int,
                       'required_models': List[str],  # Models critical for application
                       'fallback_language': str,
                       'timeout_seconds': int
                   }
        """
        super().__init__(config)
        self.config = config
        self.model_manager = None
        self.warmup_service = None
        self.initialized = False

        # Default configuration
        self.default_config = {
            'enabled': True,
            'warmup_models': ['en_core_web_sm', 'de_core_news_sm'],
            'required_models': ['en_core_web_sm'],
            'max_memory_mb': 2048,
            'max_cached_models': 3,
            'fallback_language': 'en',
            'timeout_seconds': 120,
            'validate_versions': True,
            'enable_auto_download': True
        }

        # Merge with provided config
        self.config = {**self.default_config, **(config or {})}

    async def initialize(self) -> Dict[str, Any]:
        """
        Initialize SpaCy model management infrastructure

        Returns:
            Dictionary with initialization results
        """
        start_time = datetime.now()
        result = {
            "success": False,
            "message": "",
            "warnings": [],
            "component": "spacy_model_manager",
            "initialization_time_ms": 0,
            "models_loaded": [],
            "models_available": [],
            "compatibility_report": {}
        }

        try:
            # Check if component is enabled
            if not self.config.get('enabled', True):
                result["success"] = True
                result["message"] = "SpaCy model management disabled by configuration"
                result["warnings"].append("SpaCy functionality will not be available")
                return result

            logger.info("Initializing SpaCy Model Management Infrastructure...")

            # 1. Initialize Model Manager
            logger.info("Creating SpaCy model manager instance...")
            self.model_manager = SpacyModelManager(
                max_memory_mb=self.config.get('max_memory_mb', 2048),
                max_cached_models=self.config.get('max_cached_models', 3)
            )

            # 2. Initialize Warmup Service
            logger.info("Creating model warmup service...")
            warmup_models = self.config.get('warmup_models', ['en_core_web_sm'])
            self.warmup_service = SpacyModelWarmupService(warmup_models=warmup_models)

            # 3. Perform model warmup
            logger.info(f"Warming up {len(warmup_models)} NLP models...")
            warmup_result = await self._perform_model_warmup()

            if not warmup_result.get('success', False):
                error_msg = f"Model warmup failed: {warmup_result.get('message')}"
                logger.error(error_msg)
                result["message"] = error_msg
                result["warnings"].extend(warmup_result.get('warnings', []))

                # Check if critical models failed
                if self._critical_models_failed(warmup_result):
                    raise RuntimeError("Critical NLP models failed to load")

            result["models_loaded"] = warmup_result.get('loaded_models', [])
            result["models_available"] = warmup_result.get('available_models', [])

            # 4. Validate required models
            logger.info("Validating required models...")
            validation_result = await self._validate_required_models()

            if not validation_result.get('success', False):
                result["warnings"].extend(validation_result.get('warnings', []))
                logger.warning(f"Model validation issues: {validation_result.get('message')}")

            # 5. Check compatibility
            if self.config.get('validate_versions', True):
                logger.info("Checking model compatibility...")
                compatibility = await self._check_model_compatibility()
                result["compatibility_report"] = compatibility

            # 6. Register with infrastructure registry
            infrastructure_registry.register(
                component_name="spacy_model_manager",
                instance=self.model_manager,
                metadata={
                    "warmup_service": self.warmup_service,
                    "loaded_models": result["models_loaded"],
                    "config": self.config
                }
            )

            # Mark as initialized
            self.initialized = True
            result["success"] = True
            result["message"] = "SpaCy model management initialized successfully"

            # Log statistics
            model_count = len(result["models_loaded"])
            logger.info(f"SpaCy Model Management ready - {model_count} models loaded")

            # Calculate initialization time
            end_time = datetime.now()
            init_time = (end_time - start_time).total_seconds() * 1000
            result["initialization_time_ms"] = round(init_time, 2)

        except Exception as e:
            logger.error(f"Failed to initialize SpaCy model management: {str(e)}", exc_info=True)
            result["success"] = False
            result["message"] = f"Initialization failed: {str(e)}"

            # Register error state in registry
            infrastructure_registry.register(
                component_name="spacy_model_manager",
                instance=None,
                metadata={
                    "error": str(e),
                    "initialized": False
                }
            )

        return result

    async def _perform_model_warmup(self) -> Dict[str, Any]:
        """
        Perform model warmup with timeout protection

        Returns:
            Dictionary with warmup results
        """
        try:
            # Set timeout for warmup process
            warmup_timeout = self.config.get('timeout_seconds', 120)

            # Execute warmup with timeout
            warmup_task = self.warmup_service.warmup_models_async()
            warmup_result = await asyncio.wait_for(warmup_task, timeout=warmup_timeout)

            # Parse results
            loaded_models = []
            for model_name in self.warmup_service.warmup_models:
                try:
                    # Try to get each model to confirm it's loaded
                    model = await self.model_manager.get_model_async(model_name)
                    loaded_models.append({
                        "name": model_name,
                        "loaded": True,
                        "type": "blank" if model.meta.get('lang', '') == '' else "pretrained"
                    })
                except Exception:
                    loaded_models.append({
                        "name": model_name,
                        "loaded": False,
                        "error": "Failed to load"
                    })

            return {
                "success": warmup_result['successful'] > 0,
                "message": f"{warmup_result['successful']} of {warmup_result['total_models']} models warmed up",
                "loaded_models": [m for m in loaded_models if m['loaded']],
                "available_models": self.warmup_service.warmup_models,
                "warmup_stats": warmup_result,
                "warnings": [] if warmup_result['failed'] == 0 else
                [f"{warmup_result['failed']} models failed to warm up"]
            }

        except asyncio.TimeoutError:
            logger.error(f"Model warmup timed out after {self.config.get('timeout_seconds', 120)} seconds")
            return {
                "success": False,
                "message": "Model warmup timed out",
                "loaded_models": [],
                "available_models": self.warmup_service.warmup_models,
                "warnings": ["Model warmup timeout - models may not be fully loaded"]
            }
        except Exception as e:
            logger.error(f"Model warmup failed: {str(e)}")
            return {
                "success": False,
                "message": f"Warmup failed: {str(e)}",
                "loaded_models": [],
                "available_models": self.warmup_service.warmup_models,
                "warnings": [f"Warmup error: {str(e)}"]
            }

    async def _validate_required_models(self) -> Dict[str, Any]:
        """
        Validate that all required models are available

        Returns:
            Validation results
        """
        required_models = self.config.get('required_models', ['en_core_web_sm'])
        results = {
            "success": True,
            "message": "All required models validated",
            "validated_models": [],
            "warnings": []
        }

        for model_name in required_models:
            try:
                # Try to load the model
                model = await self.model_manager.get_model_async(model_name)

                # Check if it's a blank model (download failed)
                if model.meta.get('lang', '') == '':
                    results["warnings"].append(
                        f"Model {model_name} is blank - pretrained model not available"
                    )

                results["validated_models"].append({
                    "name": model_name,
                    "available": True,
                    "version": model.meta.get('version', 'unknown'),
                    "is_blank": model.meta.get('lang', '') == ''
                })

            except Exception as e:
                results["success"] = False
                results["message"] = f"Required model {model_name} failed to load"
                results["validated_models"].append({
                    "name": model_name,
                    "available": False,
                    "error": str(e)
                })
                results["warnings"].append(f"Failed to load required model: {model_name}")

        return results

    async def _check_model_compatibility(self) -> Dict[str, Any]:
        """
        Check compatibility of loaded models with current SpaCy version

        Returns:
            Compatibility report
        """
        compatibility_report = {}

        for model_name in self.config.get('warmup_models', []):
            try:
                compat_info = self.model_manager.check_compatibility(model_name)
                compatibility_report[model_name] = compat_info

                if 'error' in compat_info:
                    logger.warning(f"Compatibility check failed for {model_name}: {compat_info['error']}")
                elif not compat_info.get('compatible', True):
                    logger.warning(
                        f"Version mismatch for {model_name}: "
                        f"SpaCy {compat_info['spaCy_version']} vs Model {compat_info['model_version']}"
                    )

            except Exception as e:
                compatibility_report[model_name] = {
                    "error": str(e),
                    "compatible": False
                }

        return compatibility_report

    def _critical_models_failed(self, warmup_result: Dict[str, Any]) -> bool:
        """
        Check if any critical models failed to load

        Args:
            warmup_result: Result from warmup process

        Returns:
            True if critical models failed
        """
        required_models = self.config.get('required_models', ['en_core_web_sm'])
        loaded_models = [m['name'] for m in warmup_result.get('loaded_models', [])]

        for required_model in required_models:
            if required_model not in loaded_models:
                return True
        return False

    async def shutdown(self) -> Dict[str, Any]:
        """
        Shutdown SpaCy model management infrastructure

        Returns:
            Shutdown results
        """
        logger.info("Shutting down SpaCy Model Management...")

        try:
            if self.model_manager:
                # Clear model cache
                self.model_manager.clear_cache()
                logger.info("Cleared SpaCy model cache")

            self.initialized = False

            return {
                "success": True,
                "message": "SpaCy model management shutdown successfully"
            }

        except Exception as e:
            logger.error(f"Error during SpaCy model shutdown: {str(e)}")
            return {
                "success": False,
                "message": f"Shutdown failed: {str(e)}"
            }

    async def health_check(self) -> Dict[str, Any]:
        """
        Perform health check on SpaCy model management

        Returns:
            Health check results
        """
        if not self.initialized:
            return {
                "healthy": False,
                "message": "SpaCy model management not initialized",
                "models_loaded": 0,
                "memory_usage_mb": 0
            }

        try:
            # Get metrics from model manager
            metrics = self.model_manager.get_metrics() if self.model_manager else {}

            # Check if critical models are loaded
            required_models = self.config.get('required_models', ['en_core_web_sm'])
            loaded_models = metrics.get('currently_loaded', [])

            critical_models_loaded = all(
                any(req in loaded for loaded in loaded_models)
                for req in required_models
            )

            health_status = {
                "healthy": critical_models_loaded,
                "message": "All critical models loaded" if critical_models_loaded
                else "Critical models missing",
                "models_loaded": len(loaded_models),
                "memory_usage_mb": metrics.get('memory_usage_mb', 0),
                "cache_hits": metrics.get('cache_hits', 0),
                "cache_misses": metrics.get('cache_misses', 0),
                "load_success_rate": (
                                             metrics.get('load_successes', 0) / max(metrics.get('load_attempts', 1), 1)
                                     ) * 100
            }

            if not critical_models_loaded:
                health_status["missing_models"] = [
                    req for req in required_models
                    if not any(req in loaded for loaded in loaded_models)
                ]

            return health_status

        except Exception as e:
            logger.error(f"Health check failed: {str(e)}")
            return {
                "healthy": False,
                "message": f"Health check error: {str(e)}",
                "models_loaded": 0,
                "memory_usage_mb": 0
            }