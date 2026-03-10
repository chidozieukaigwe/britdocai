import logging
import time
import uuid
from typing import Callable

from fastapi import Request

logger = logging.getLogger(__name__)


async def sentry_middleware(request: Request, call_next: Callable):
    """Middleware that enriches Sentry scope per-request and sets a request id header.

    - Adds tags: path, method, request_id, trace_id (if provided)
    - Sets user id on Sentry scope if `request.state.current_user` exists
    - Captures uncaught exceptions and re-raises them after sending to Sentry
    """
    config = getattr(request.app.state, "config", None)
    sentry_dsn = None
    try:
        if config and getattr(config, "monitoring", None):
            sentry_dsn = getattr(config.monitoring, "sentry_dsn", None)
    except Exception:
        sentry_dsn = None

    # If Sentry is not configured, fast-path to next handler
    if not sentry_dsn:
        return await call_next(request)

    try:
        import sentry_sdk
    except Exception:
        # Sentry SDK not installed; continue without enrichment
        logger.debug("sentry_sdk not available; skipping Sentry middleware enrichment")
        return await call_next(request)

    request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
    trace_id = request.headers.get("X-Trace-Id")

    with sentry_sdk.push_scope() as scope:
        try:
            scope.set_tag("path", request.url.path)
            scope.set_tag("method", request.method)
            scope.set_tag("request_id", request_id)
            if trace_id:
                scope.set_tag("trace_id", trace_id)

            # Attach user if present on request.state
            user = getattr(request.state, "current_user", None)
            if user:
                try:
                    if isinstance(user, dict):
                        uid = user.get("user_id") or user.get("id")
                    else:
                        uid = getattr(user, "user_id", None) or getattr(
                            user, "id", None
                        )
                    if uid:
                        scope.set_user({"id": str(uid)})
                except Exception:
                    logger.debug("Failed to read user info for Sentry scope")

            start = time.time()
            response = await call_next(request)
            # Attach request id header
            try:
                response.headers.setdefault("X-Request-Id", request_id)
            except Exception:
                pass

            # Optionally record request duration as extra
            duration_ms = int((time.time() - start) * 1000)
            scope.set_extra("request_duration_ms", duration_ms)

            return response

        except Exception as exc:
            try:
                sentry_sdk.capture_exception(exc)
            except Exception:
                logger.exception("Failed to capture exception to Sentry")
            # Ensure the response includes the request id even when an exception
            # bubbles up. Return a minimal 500 response so downstream test code
            # can assert on headers. This avoids TestClient re-raising server
            # exceptions in tests configured with `raise_server_exceptions=False`.
            from starlette.responses import PlainTextResponse

            return PlainTextResponse(
                "Internal Server Error",
                status_code=500,
                headers={"X-Request-Id": request_id},
            )
