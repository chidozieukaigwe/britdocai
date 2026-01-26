# app/middleware/performance.py
import time
import logging
from typing import Callable
from fastapi import Request, Response
from fastapi.routing import APIRoute
from contextlib import asynccontextmanager

logger = logging.getLogger('app.middleware.performance_middleware')

async def performance_middleware(request: Request, call_next: Callable) -> Response:
    """
    Function-based middleware for performance monitoring.

    Features:
    1. Measures request processing time
    2. Logs slow endpoints
    3. Adds performance headers
    4. Handles exceptions gracefully
    """
    # Generate unique request ID for tracing
    request_id = request.headers.get("X-Request-ID") or f"req_{int(time.time() * 1000)}"

    # Record start time
    start_time = time.time()
    start_perf_counter = time.perf_counter()

    # Initialize metrics
    metrics = {
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "query": str(request.url.query),
        "client": request.client.host if request.client else "unknown"
    }

    try:
        # Process the request
        response = await call_next(request)

        # Calculate timing
        end_time = time.time()
        end_perf_counter = time.perf_counter()

        wall_time = end_time - start_time
        cpu_time = end_perf_counter - start_perf_counter

        # Add to metrics
        metrics.update({
            "status_code": response.status_code,
            "wall_time": wall_time,
            "cpu_time": cpu_time,
            "success": True
        })

        # Log slow requests
        if wall_time > 2.0:  # 2 seconds threshold
            logger.warning(
                f"SLOW_REQUEST {request.method} {request.url.path} "
                f"took {wall_time:.3f}s (CPU: {cpu_time:.3f}s) "
                f"[{request_id}]"
            )
        elif wall_time > 0.5:  # 0.5 seconds threshold for info
            logger.info(
                f"REQUEST {request.method} {request.url.path} "
                f"took {wall_time:.3f}s [{request_id}]"
            )

        # Add performance headers
        response.headers.update({
            "X-Request-ID": request_id,
            "X-Process-Time": f"{wall_time:.3f}",
            "X-Process-Time-CPU": f"{cpu_time:.3f}",
            "X-Processed-At": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        })

        return response

    except Exception as e:
        # Handle exceptions and still record timing
        end_time = time.time()
        wall_time = end_time - start_time

        metrics.update({
            "status_code": 500,
            "wall_time": wall_time,
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__
        })

        logger.error(
            f"REQUEST_ERROR {request.method} {request.url.path} "
            f"failed after {wall_time:.3f}s: {str(e)} [{request_id}]"
        )

        # Re-raise the exception
        raise

    finally:
        # Always log the request (could send to metrics service)
        self._record_metrics(metrics)


def _record_metrics(metrics: dict):
    """
    Record metrics to logging system.
    In production, you might send this to:
    - Prometheus
    - Datadog
    - CloudWatch
    - InfluxDB
    """
    # Simple logging for now
    log_data = {
        "type": "request_metrics",
        "timestamp": time.time(),
        **metrics
    }

    # Could write to file, send to metrics service, etc.
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"Metrics: {log_data}")


# Optional: Route-specific middleware for more granular control
def create_route_specific_middleware(threshold: float = 1.0):
    """
    Create middleware with configurable threshold.
    Useful for different routes having different SLAs.
    """

    async def route_middleware(request: Request, call_next: Callable) -> Response:
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time

        if process_time > threshold:
            logger.warning(
                f"Route threshold exceeded: {request.url.path} "
                f"took {process_time:.3f}s (threshold: {threshold}s)"
            )

        response.headers["X-Process-Time"] = f"{process_time:.3f}"
        return response

    return route_middleware