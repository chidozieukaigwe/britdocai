from typing import Optional
import logging
import os
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from user_management.auth.auth import decode_jwt_token  # decode helper from auth module
from user_management.services.user_service import UserService

logger = logging.getLogger("app.middleware.auth")


class AuthParsingMiddleware(BaseHTTPMiddleware):
    """Middleware that parses the Authorization header and attaches a user (if found)
    to request.state.user but does not enforce active status or raise HTTP errors.

    This middleware's purpose is to centralize token decoding in one place while
    leaving enforcement (is_active, quota checks, etc.) to route dependencies.

    This removes the previous global AUTH_MIDDLEWARE_STRICT/AUTH_MIDDLEWARE_WHITELIST
    flags and avoids protecting routes by default. Tests and routes should use
    dependencies like get_current_active_user when they need strict enforcement.
    """

    async def dispatch(self, request: Request, call_next):
        try:
            auth_header: Optional[str] = request.headers.get("authorization")
            request.state.user = None

            if auth_header:
                # Expecting Bearer <token>
                parts = auth_header.split()
                if len(parts) == 2 and parts[0].lower() == "bearer":
                    token = parts[1]
                    try:
                        # Decode token to get claims (do not raise to caller)
                        payload = decode_jwt_token(token)
                        user_id = payload.get("sub")
                        if user_id:
                            # Use UserService to fetch user by id
                            user_service = UserService()
                            user = await user_service.get_user_by_id(user_id)
                            request.state.user = user
                    except Exception as e:
                        # Do not raise here; route deps should enforce auth.
                        logger.debug(f"Auth parsing middleware: token decode failed: {e}")
                else:
                    logger.debug("Auth parsing middleware: malformed authorization header")

        except Exception as e:
            logger.exception(f"Unexpected error in AuthParsingMiddleware: {e}")

        response = await call_next(request)
        return response


# Backwards-compat helper used by some tests/plugins that monkeypatch the module-level
# symbol. Expose a simple function that dependencies/tests may import.
async def parse_request_for_user(request: Request):
    return getattr(request.state, "user", None)


# Backwards-compatible functional middleware for code (and tests) that import
# `auth_middleware` from this module and register it via `app.middleware("http")(auth_middleware)`.
# Keep behavior identical to the class-based implementation above.
async def auth_middleware(request: Request, call_next):
    try:
        auth_header: Optional[str] = request.headers.get("authorization")
        request.state.user = None

        if auth_header:
            # Expecting Bearer <token>
            parts = auth_header.split()
            if len(parts) == 2 and parts[0].lower() == "bearer":
                token = parts[1]
                try:
                    # Decode token to get claims (do not raise to caller)
                    payload = decode_jwt_token(token)
                    user_id = payload.get("sub")
                    if user_id:
                        # Use UserService to fetch user by id
                        user_service = UserService()
                        user = await user_service.get_user_by_id(user_id)
                        request.state.user = user
                except Exception as e:
                    # Do not raise here; route deps should enforce auth.
                    logger.debug(f"Auth parsing middleware: token decode failed: {e}")
            else:
                logger.debug("Auth parsing middleware: malformed authorization header")

    except Exception as e:
        logger.exception(f"Unexpected error in auth_middleware: {e}")

    response = await call_next(request)
    return response
