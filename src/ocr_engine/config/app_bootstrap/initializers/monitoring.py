import logging
import logging.config
import sys
from pathlib import Path
from typing import Any, Dict

import sentry_sdk

from ocr_engine.config.app_bootstrap.base import ComponentInitializer

logger = logging.getLogger(__name__)


class MonitoringInitializer(ComponentInitializer):
    """Monitoring and logging initializer"""

    async def initialize(self) -> Dict[str, Any]:
        """Initialize monitoring system"""
        try:
            logger.info("Initializing monitoring system")

            # Setup logging first
            await self._setup_logging()

            # Initialize Sentry for error tracking
            sentry_initialized = await self._initialize_sentry()

            # Setup metrics if enabled
            metrics_initialized = False
            if self.config.enable_metrics:
                metrics_initialized = await self._setup_metrics()

            self.initialized = True
            logger.info("Monitoring system initialized successfully")

            return {
                "success": True,
                "message": "Monitoring system initialized",
                "log_level": self.config.log_level,
                "sentry_initialized": sentry_initialized,
                "metrics_initialized": metrics_initialized,
                "enable_json_logging": self.config.enable_json_logging,
            }

        except Exception as e:
            # Use basic logging since logging might not be configured yet
            print(f"Failed to initialize monitoring: {str(e)}", file=sys.stderr)
            return {
                "success": False,
                "message": f"Monitoring initialization failed: {str(e)}",
                "error": str(e),
            }

    async def _setup_logging(self):
        """Configure logging system"""

        # Determine formatter class based on availability
        if self.config.enable_json_logging:
            try:
                from pythonjsonlogger import jsonlogger

                formatter_class = "pythonjsonlogger.jsonlogger.JsonFormatter"
            except ImportError:
                logger.warning(
                    "python-json-logger not installed, falling back to standard logging"
                )
                self.config.enable_json_logging = False
                formatter_class = "standard"
        else:
            formatter_class = "standard"

        log_config = {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {
                    "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    "datefmt": "%Y-%m-%d %H:%M:%S",
                }
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "standard",
                    "stream": sys.stdout,
                }
            },
            "root": {"handlers": ["console"], "level": self.config.log_level},
            "loggers": {
                "uvicorn": {
                    "handlers": ["console"],
                    "level": "INFO",
                    "propagate": False,
                },
                "uvicorn.error": {"level": "INFO"},
                "uvicorn.access": {
                    "handlers": ["console"],
                    "level": "INFO",
                    "propagate": False,
                },
                "user_management": {
                    "handlers": ["console"],
                    "level": "INFO",
                    "propagate": False,
                },
            },
        }

        # Add JSON formatter if enabled and available
        if self.config.enable_json_logging and formatter_class != "standard":
            log_config["formatters"]["json"] = {
                "()": formatter_class,
                "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
            }
            log_config["handlers"]["console"]["formatter"] = "json"

        # Add file handler if log_file is specified
        if self.config.log_file:
            log_path = Path(self.config.log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)

            log_config["handlers"]["file"] = {
                "class": "logging.handlers.RotatingFileHandler",
                "filename": str(log_path),
                "formatter": "standard",
                "maxBytes": self.config.log_rotation_size,
                "backupCount": self.config.log_backup_count,
            }

            log_config["root"]["handlers"].append("file")

        # Apply logging configuration
        logging.config.dictConfig(log_config)

        # Capture warnings
        logging.captureWarnings(True)

        logger.debug(f"Logging configured with level {self.config.log_level}")

    async def _initialize_sentry(self) -> bool:
        """Initialize Sentry error tracking"""
        if not self.config.sentry_dsn:
            logger.info("Sentry DSN not provided, skipping Sentry initialization")
            return False
        try:
            # MonitoringConfig may not include higher-level fields like `debug`
            # or `environment`. If they're missing, fall back to the global
            # AppConfig values to avoid attribute errors.
            try:
                from ocr_engine.config.factory import get_config

                app_cfg = get_config()
            except Exception:
                app_cfg = None

            debug_mode = getattr(self.config, "debug", None)
            if debug_mode is None and app_cfg is not None:
                debug_mode = getattr(app_cfg, "debug", False)

            env = getattr(self.config, "environment", None)
            if env is None and app_cfg is not None:
                # app_cfg.environment is an Enum; use its value for Sentry
                env = getattr(app_cfg, "environment", None)
                if hasattr(env, "value"):
                    env = env.value

            # Determine release/version for Sentry. Prefer explicit config, then
            # application config, then package metadata if available.
            release = getattr(self.config, "release", None)
            if release is None and app_cfg is not None:
                release = getattr(app_cfg, "version", None) or getattr(
                    app_cfg, "release", None
                )
            if not release:
                try:
                    # importlib.metadata is available on py3.8+; use package name from pyproject
                    try:
                        from importlib import metadata as importlib_metadata
                    except Exception:
                        import importlib_metadata

                    release = importlib_metadata.version("britdocai")
                except Exception:
                    release = None

            sentry_sdk.init(
                dsn=self.config.sentry_dsn,
                traces_sample_rate=1.0 if debug_mode else 0.1,
                profiles_sample_rate=1.0 if debug_mode else 0.1,
                profile_lifecycle="trace",
                environment=env,
                release=release,
                debug=bool(debug_mode),
                send_default_pii=False,
                enable_logs=True,
            )

            logger.info(f"Sentry initialized for {env} environment")
            return True

        except Exception as e:
            logger.warning(f"Failed to initialize Sentry: {str(e)}")
            return False

    async def _setup_metrics(self) -> bool:
        """Setup metrics collection"""
        try:
            # Prometheus removed in favor of Sentry metrics. Application emits
            # metrics via `ocr_engine.metrics.sentry_metrics` wrappers.
            logger.info("Using Sentry for metrics (Prometheus removed)")
            return True

        except Exception as e:
            logger.warning(f"Failed to setup metrics: {str(e)}")
            return False

    async def shutdown(self):
        """Shutdown monitoring system"""
        try:
            # Flush Sentry events
            if self.config.sentry_dsn:
                sentry_sdk.flush()

            # Shutdown metrics
            logger.info("Monitoring system shutdown complete")

        except Exception as e:
            logger.error(f"Error shutting down monitoring: {str(e)}")

    async def health_check(self) -> Dict[str, Any]:
        """Check monitoring health"""
        return {
            "healthy": True,
            "message": "Monitoring system is healthy",
            "log_level": self.config.log_level,
            "enable_metrics": self.config.enable_metrics,
            "log_file": self.config.log_file or "N/A",
        }
