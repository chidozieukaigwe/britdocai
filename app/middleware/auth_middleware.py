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
            # Provide both `user` and `current_user` state names for backwards
            # compatibility with code that probes either attribute.
            request.state.user = None
            request.state.current_user = None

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

                            # Attach user to request state for downstream use
                            request.state.user = user
                            request.state.current_user = user

                            # Add a lazily-evaluated subscription loader to avoid
                            # forcing an extra DB hit on every request.
                            # Callers can `await user.load_subscription()` to populate
                            # `user.subscription` and `user.tier` when needed.
                            try:
                                from business_operations.services.subscription_service import SubscriptionService

                                async def _load_subscription():
                                    try:
                                        sub_svc = SubscriptionService()
                                        sub = await sub_svc.get_subscription(str(getattr(user, 'id', getattr(user, 'user_id', None))))
                                        if sub is not None:
                                            # subscription may be a pydantic model; store the dict for tests/consumers
                                            try:
                                                # prefer model_dump if available
                                                sub_dict = sub.model_dump()
                                            except Exception:
                                                # fallback to __dict__
                                                sub_dict = sub.__dict__ if hasattr(sub, '__dict__') else dict(sub)
                                            setattr(user, 'subscription', sub_dict)
                                            # expose tier as a top-level attribute for convenience
                                            setattr(user, 'tier', sub_dict.get('tier'))
                                        return getattr(user, 'subscription', None)
                                    except Exception:
                                        # Don't let subscription loading break request flow
                                        logger.debug("AuthParsingMiddleware: subscription load failed", exc_info=True)
                                        return None

                                # Attach loader but don't call it here.
                                setattr(user, 'load_subscription', _load_subscription)
                            except Exception:
                                # If SubscriptionService isn't available in this context, ignore.
                                logger.debug("AuthParsingMiddleware: SubscriptionService not available; skipping lazy loader")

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
        request.state.current_user = None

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
                        request.state.current_user = user

                        try:
                            from business_operations.services.subscription_service import SubscriptionService

                            async def _load_subscription():
                                try:
                                    sub_svc = SubscriptionService()
                                    sub = await sub_svc.get_subscription(str(getattr(user, 'id', getattr(user, 'user_id', None))))
                                    if sub is not None:
                                        try:
                                            sub_dict = sub.model_dump()
                                        except Exception:
                                            sub_dict = sub.__dict__ if hasattr(sub, '__dict__') else dict(sub)
                                        setattr(user, 'subscription', sub_dict)
                                        setattr(user, 'tier', sub_dict.get('tier'))
                                    return getattr(user, 'subscription', None)
                                except Exception:
                                    logger.debug("auth_middleware: subscription load failed", exc_info=True)
                                    return None

                            setattr(user, 'load_subscription', _load_subscription)
                        except Exception:
                            logger.debug("auth_middleware: SubscriptionService not available; skipping lazy loader")

                except Exception as e:
                    # Do not raise here; route deps should enforce auth.
                    logger.debug(f"Auth parsing middleware: token decode failed: {e}")
            else:
                logger.debug("Auth parsing middleware: malformed authorization header")

    except Exception as e:
        logger.exception(f"Unexpected error in auth_middleware: {e}")

    response = await call_next(request)
    return response
