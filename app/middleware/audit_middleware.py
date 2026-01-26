import time
from typing import Optional

from fastapi import Request

from audit_compliance.models.audit_models import AuditAction
from audit_compliance.services.audit_service import AuditService

# @todo generate logging middleware - check what type of logging should be used within middleware files

async def audit_middleware(request: Request, call_next):
    """Middleware to log all API requests"""
    try:
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time

        # Only log successful requests (2xx, 3xx status codes)
        if response.status_code < 400:
            # Extract user info from request state if available
            user_id = getattr(request.state, 'user_id', None)
            user_email = getattr(request.state, 'user_email', None)
            user_role = getattr(request.state, 'user_role', None)

            # Determine action based on route
            action = get_action_from_route(request.url.path, request.method)

            if action:  # Only log if we can determine the action
                # Get db from infrastructure registry
                db = get_db_from_request(request)
                if db:
                    await AuditService.log_action_with_db(
                        db=db,
                        action=action,
                        user_id=user_id,
                        user_email=user_email,
                        user_role=user_role,
                        ip_address=request.client.host if request.client else None,
                        user_agent=request.headers.get('User-Agent'),
                        details={
                            'method': request.method,
                            'path': request.url.path,
                            'status_code': response.status_code,
                            'process_time': process_time,
                        }
                    )

        return response
    except Exception as e:
        # Don't let audit failures break the request
        # Use proper logging instead of print in production
        import logging
        logging.getLogger(__name__).warning(f"Audit middleware error: {e}")
        # Re-raise if it's not an audit-related error
        # For now, just log and continue
        response = await call_next(request) if 'response' not in locals() else response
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
        from ocr_engine.config.infrastructure.registry import infrastructure_registry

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