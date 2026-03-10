import time
from typing import Optional

from fastapi import Request

from audit_compliance.services.audit_service import AuditService

# @todo generate logging middleware - check what type of logging should be used within middleware files


async def audit_middleware(request: Request, call_next):
    """Middleware to log all API requests"""
    # First, ensure we propagate errors coming from the endpoint itself.
    start_time = time.time()
    try:
        response = await call_next(request)
    except Exception:
        # If the endpoint raised, we should re-raise so normal error handling applies.
        # Log that the audit middleware observed an endpoint exception and re-raise.
        import logging

        logging.getLogger(__name__).warning(
            "Audit middleware observed endpoint exception; propagating"
        )
        raise

    # If we got a response, compute process time and attempt to log audit info.
    process_time = time.time() - start_time

    # Only log successful requests (2xx, 3xx status codes)
    if response.status_code < 400:
        # Extract user info from request state if available
        user_id = getattr(request.state, "user_id", None)
        user_email = getattr(request.state, "user_email", None)
        user_role = getattr(request.state, "user_role", None)

        # Determine action based on route
        action = get_action_from_route(request.url.path, request.method)

        if action:  # Only log if we can determine the action
            # Get db from infrastructure registry
            try:
                db = get_db_from_request(request)
                if db is not None:
                    # Protect audit logging errors so they don't break responses
                    try:
                        await AuditService.log_action_with_db(
                            db=db,
                            action=action,
                            user_id=user_id,
                            user_email=user_email,
                            user_role=user_role,
                            ip_address=request.client.host if request.client else None,
                            user_agent=request.headers.get("User-Agent"),
                            details={
                                "method": request.method,
                                "path": request.url.path,
                                "status_code": response.status_code,
                                "process_time": process_time,
                            },
                        )
                    except Exception as e:
                        import logging

                        logging.getLogger(__name__).warning(
                            f"Audit logging failed: {e}"
                        )
            except Exception:
                # If retrieving DB raises, skip audit logging but don't break the response
                pass

    return response


def get_db_from_request(request: Request):
    """
    Get database connection from infrastructure registry.

    This follows the same pattern as DatabaseService initialization.
    Returns None if infrastructure is not ready, allowing audit to skip
    without breaking the request.
    """
    try:
        # Import here to avoid circular imports
        from ocr_engine.config.infrastructure.registry import \
            infrastructure_registry

        # Direct access to the database from registry
        # This is what DatabaseService.__init__() does
        return infrastructure_registry.get("mongodb_database")

    except Exception:
        # If any error occurs (registry not initialized, key not found, etc.)
        # Return None to skip audit logging for this request
        # This is safe because audit logging is non-critical
        return None


# In audit_middleware.py, update get_action_from_route:
# In audit_middleware.py, update get_action_from_route:
def get_action_from_route(path: str, method: str) -> Optional[str]:
    """Map route and method to audit action - returns string values matching AuditAction enum"""
    route_actions = {
        ("/api/v1/auth/login", "POST"): "user:login",
        ("/api/v1/auth/logout", "POST"): "user:logout",
        ("/api/v1/auth/register", "POST"): "user:register",
        ("/api/v1/auth/verify-email", "POST"): "user:verify_email",
        ("/api/v1/auth/forgot-password", "POST"): "user:password_reset",
        ("/api/v1/auth/reset-password", "POST"): "user:password_reset",
    }

    # Check exact matches first
    action = route_actions.get((path, method))
    if action:
        return action

    # Check pattern matches
    if path.startswith("/api/v1/documents") and method == "POST":
        return "document:upload"
    elif path.startswith("/api/v1/documents") and method == "GET":
        return "document:download"
    elif path.startswith("/api/v1/documents") and method == "DELETE":
        return "document:delete"

    return None
