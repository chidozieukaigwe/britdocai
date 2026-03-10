#!/usr/bin/env python3
"""Application entrypoint for FastAPI app."""
import os
import sys
from datetime import datetime

# Ensure `src/` and project root are on `sys.path` so imports work in containers/tests
_CURRENT_DIR = os.path.dirname(__file__)
_PROJECT_ROOT = os.path.abspath(os.path.join(_CURRENT_DIR, ".."))
_SRC_DIR = os.path.join(_PROJECT_ROOT, "src")
for _p in (_SRC_DIR, _PROJECT_ROOT):
    if _p and _p not in sys.path:
        sys.path.insert(0, _p)
import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.middleware.api_quota_middleware import api_quota_middleware
from app.middleware.audit_middleware import audit_middleware
from app.middleware.auth_middleware import auth_middleware
from app.middleware.rate_limiting import rate_limit_middleware
from app.middleware.security_headers import security_headers_middleware
from app.middleware.sentry_middleware import sentry_middleware
from business_operations.api.v1 import \
    business_operations as business_operations_api
from business_operations.api.v1.admin_billing import \
    router as admin_billing_router
from ocr_engine.config.app_bootstrap import ApplicationBootstrap
from ocr_engine.config.dependencies import (get_cache_service,
                                            get_database_service,
                                            get_storage_service)
from ocr_engine.config.factory import AppConfig, Environment, get_config
from ocr_engine.config.infrastructure.registry import infrastructure_registry
from orchestrator.api.v1 import features_api, pipeline_orchestrator_api
from services.cache import CacheService
from services.database import DatabaseService
from services.storage import StorageService
from user_management.api.v1 import auth

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager - ONLY handles infrastructure
    """
    config = get_config()

    # Startup - INFRASTRUCTURE ONLY
    logger.info(f"Starting application in {config.environment.value}")

    try:
        # Initialize INFRASTRUCTURE ONLY
        bootstrap = ApplicationBootstrap(config)
        bootstrap_result = await bootstrap.initialize()

        if not bootstrap_result["success"]:
            logger.error(
                f"Infrastructure bootstrap failed: {bootstrap_result['errors']}"
            )
            if config.environment == Environment.PRODUCTION:
                raise RuntimeError("Infrastructure bootstrap failed")

        # Store infrastructure bootstrap in app state
        app.state.bootstrap = bootstrap
        app.state.bootstrap_result = bootstrap_result
        app.state.config = config
        app.state.startup_time = time.time()

        logger.info("Infrastructure ready. Application can now use business services.")
        yield

    except Exception as e:
        logger.critical(f"Application startup failed: {str(e)}", exc_info=True)
        raise

    finally:
        # Shutdown - INFRASTRUCTURE ONLY
        logger.info("Shutting down infrastructure...")
        if hasattr(app.state, "bootstrap"):
            await app.state.bootstrap.shutdown()
        logger.info("Infrastructure shutdown complete")


# Create FastAPI application
app = FastAPI(
    title=get_config().api.title,
    version=get_config().api.version,
    description="OCR SaaS MVP API",
    docs_url="/docs" if not get_config().is_production() else None,
    redoc_url="/redoc" if not get_config().is_production() else None,
    lifespan=lifespan,
)


def get_app_config() -> AppConfig:
    """Get app config"""
    return app.state.config


from ocr_engine.utils.secrets import read_secret

# Add middleware
config = get_config()

# Configure CORS from AppConfig. In production we require explicit origins (no '*').
try:
    cors_origins = config.api.cors_origins or []
    # Normalize values and strip whitespace
    cors_origins = [o.strip() for o in cors_origins if isinstance(o, str) and o.strip()]
    if config.is_production():
        if not cors_origins or cors_origins == ["*"]:
            logger.error(
                "Production requires explicit CORS_ORIGINS. Set CORS_ORIGINS env var to your frontend origin(s)."
            )
            raise RuntimeError(
                "CORS_ORIGINS must be set to specific origins in production"
            )
    # In non-production default to allow all when not configured
    allow_origins = cors_origins if cors_origins else ["*"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
except Exception as e:
    logger.critical(f"Failed to configure CORS middleware: {e}")
    raise

try:
    app.middleware("http")(security_headers_middleware)
    # Enrich Sentry scope per-request (if configured)
    app.middleware("http")(sentry_middleware)
    # Optionally register global auth middleware in production or when explicitly requested via env
    # Controlled global registration: enable global auth middleware only when
    # AUTH_MIDDLEWARE_GLOBAL environment variable is set to 'true'. Avoid relying on
    # config.is_production() at import time because tests set APP_ENV later which causes
    # a race condition where middleware may be registered unintentionally.
    try:
        register_global_auth = (
            os.getenv("AUTH_MIDDLEWARE_GLOBAL", "false").lower() == "true"
        )
        # Log the decision for easier debugging in CI/tests
        logger.debug(
            f"Register global auth middleware: {register_global_auth} (AUTH_MIDDLEWARE_GLOBAL={os.getenv('AUTH_MIDDLEWARE_GLOBAL')})"
        )
    except Exception:
        register_global_auth = False

    if register_global_auth:
        app.middleware("http")(auth_middleware)

    if config.api.rate_limit_per_minute > 0 and not config.is_testing():
        app.middleware("http")(rate_limit_middleware)
    # Add API quota middleware for /api/ routes (requires auth to set request.state.current_user)
    if not config.is_testing():
        app.middleware("http")(api_quota_middleware)
    app.middleware("http")(audit_middleware)
except Exception as e:
    logger.error(f"Middleware loading failed {e}")

# Include routers with dependencies
# app.include_router(
#     health.router,
#     prefix="/health",
#     tags=["health"]
# )

app.include_router(
    auth.router,
    prefix="/api/auth",
    tags=["auth"],
)

app.include_router(
    pipeline_orchestrator_api.router,
    prefix="/api/v1/pipeline",
    tags=["pipeline_orchestrator"],
)

app.include_router(
    features_api.router,
    prefix="/api/v1",
    tags=["features"],
)

# Business operations router (billing, usage)
app.include_router(
    business_operations_api.router,
    prefix="/api/v1/business",
    tags=["business_operations"],
)

# Mount admin billing routes under the business internal prefix so internal
# admin endpoints match the expected paths used by TRUE_E2E tests.
app.include_router(admin_billing_router, prefix="/api/v1/business/internal")


# Root endpoint
@app.get("/")
async def root(config: AppConfig = Depends(get_app_config)):
    """Root endpoint"""
    return {
        "message": "BritDocAi API",
        "version": config.api.version,
        "environment": config.environment.value,
        "infrastructure": "ready"
        if infrastructure_registry.is_initialized()
        else "not ready",
    }


# In your main.py or wherever you define routes


@app.get("/health")
async def health_check():
    """Health check endpoint for load balancers and monitoring"""
    try:
        # Provide top-level health with links to liveness/readiness
        return {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "service": "ocr-api",
            "version": "1.0.0",
            "links": {
                "liveness": "/health/live",
                "readiness": "/health/ready",
                "infrastructure": "/infrastructure/health",
                "services": "/services/health",
            },
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(status_code=503, detail="Service unhealthy")


@app.get("/health/live")
async def liveness():
    """Liveness probe - application process alive.

    This should be a fast check that returns 200 when the process is responsive.
    """
    try:
        uptime = None
        if hasattr(app.state, "startup_time"):
            uptime = time.time() - app.state.startup_time

        return {
            "status": "alive",
            "timestamp": datetime.now().isoformat(),
            "uptime_seconds": uptime,
        }
    except Exception as e:
        logger.error(f"Liveness probe failed: {e}")
        raise HTTPException(status_code=503, detail="Not alive")


@app.get("/health/ready")
async def readiness():
    """Readiness probe - verifies infrastructure and core services are available.

    Returns 200 when infra (DB, cache, storage) and application bootstrap are ready.
    Returns 503 when one or more critical dependencies are unhealthy.
    """
    # Check bootstrap/infrastructure
    try:
        if (
            not hasattr(app.state, "bootstrap")
            or not infrastructure_registry.is_initialized()
        ):
            raise HTTPException(
                status_code=503, detail="Infrastructure not initialized"
            )

        infra_health = await app.state.bootstrap.health_check()
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Readiness infra check failed: {e}")
        raise HTTPException(
            status_code=503, detail="Infrastructure health check failed"
        )

    # Check business services
    try:
        db = get_database_service()
        cache = await get_cache_service()
        storage = get_storage_service()

        services_results = {
            "database": await db.health_check(),
            "cache": await cache.health_check(),
            "storage": await storage.health_check(),
        }
    except HTTPException as he:
        logger.error(f"Readiness service dependency unavailable: {he.detail}")
        raise
    except Exception as e:
        logger.error(f"Readiness service check failed: {e}")
        raise HTTPException(
            status_code=503, detail="Service dependency health check failed"
        )

    # Aggregate results
    unhealthy = [
        name
        for name, result in services_results.items()
        if not result.get("healthy", False)
    ]

    overall = {
        "infrastructure": infra_health,
        "services": services_results,
        "overall": "healthy",
    }

    if unhealthy:
        overall["overall"] = "unhealthy"
        overall["unhealthy_services"] = unhealthy
        raise HTTPException(status_code=503, detail=overall)

    return overall


# Infrastructure health endpoint


@app.get("/infrastructure/health")
async def infrastructure_health():
    """Check infrastructure health"""
    if not hasattr(app.state, "bootstrap"):
        return {"status": "bootstrap_not_initialized"}

    health = await app.state.bootstrap.health_check()
    return health


# Business services health endpoint
@app.get("/services/health")
async def services_health(
    db: DatabaseService = Depends(get_database_service),
    cache: CacheService = Depends(get_cache_service),
    storage: StorageService = Depends(get_storage_service),
):
    """Check business services health"""
    results = {
        "database": await db.health_check(),
        "cache": await cache.health_check(),
        "storage": await storage.health_check(),
        "overall": "healthy",
    }

    # Determine overall health
    unhealthy = [
        name
        for name, result in results.items()
        if name != "overall" and not result.get("healthy", False)
    ]

    if unhealthy:
        results["overall"] = "unhealthy"
        results["unhealthy_services"] = unhealthy

    return results


# Configuration endpoint (development only)
@app.get("/config/info")
async def config_info(
    config: AppConfig = Depends(get_app_config), request: Request = None
):
    """Get configuration info (development only)"""
    if config.environment == Environment.PRODUCTION:
        raise HTTPException(
            status_code=403, detail="Configuration info not available in production"
        )

    # Safe configuration info (without secrets)
    return {
        "environment": config.environment.value,
        "debug": config.debug,
        "api": {
            "title": config.api.title,
            "version": config.api.version,
            "cors_origins": config.api.cors_origins,
            "rate_limit": config.api.rate_limit_per_minute,
        },
        "storage": {
            "provider": config.storage.provider.value,
            "bucket": config.storage.bucket_name,
            "region": config.storage.region,
        },
        "cache": {
            "enabled": config.enable_cache,
            "key_prefix": config.cache.key_prefix,
            "default_ttl": config.cache.default_ttl,
        },
        "ocr": {
            "languages": config.ocr.tesseract_languages,
            "batch_size": config.ocr.batch_size,
            "concurrent_processes": config.ocr.max_concurrent_processes,
        },
        "monitoring": {
            "log_level": config.monitoring.log_level,
            "enable_metrics": config.monitoring.enable_metrics,
        },
        "features": {
            "async_processing": config.enable_async_processing,
            "webhooks": config.enable_webhook,
            "cache": config.enable_cache,
        },
    }


# Metrics endpoint (if enabled)
if config.monitoring.enable_metrics:
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    @app.get("/metrics")
    async def metrics(request: Request):
        """Prometheus metrics endpoint. Protected by `METRICS_AUTH_TOKEN` when set."""
        try:
            cfg = get_config()
            token_cfg = cfg.monitoring.metrics_auth_token or ""
        except Exception:
            token_cfg = ""

        if token_cfg:
            # Accept Authorization: Bearer <token> or X-METRICS-AUTH: <token>
            auth_header = request.headers.get("authorization")
            token = None
            if auth_header and auth_header.lower().startswith("bearer "):
                token = auth_header.split(None, 1)[1].strip()
            else:
                token = request.headers.get("x-metrics-auth")

            if not token or token != token_cfg:
                raise HTTPException(status_code=401, detail="Unauthorized")

        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
