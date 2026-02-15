from types import SimpleNamespace
from fastapi import Request, HTTPException
import logging
from ocr_engine.config.dependencies import get_database_service
from user_management.auth.auth import decode_jwt_token
import os
from typing import Optional

logger = logging.getLogger(__name__)


def _is_path_whitelisted(path: str, whitelist_env: Optional[str]) -> bool:
    """Return True if the request path starts with any prefix in the comma-separated whitelist."""
    if not whitelist_env:
        return False
    prefixes = [p.strip() for p in whitelist_env.split(',') if p.strip()]
    for p in prefixes:
        if path.startswith(p):
            return True
    return False


async def auth_middleware(request: Request, call_next):
    """Configurable authentication middleware.

    Behaviour modes controlled by `AUTH_MIDDLEWARE_STRICT` environment variable:
    - Strict (true): for paths starting with /api/, require a valid Bearer token. If token is missing or invalid, respond 401.
    - Lenient (false, default): behave as before (fail-open). Decode token if present and set request.state.current_user when possible.

    Additionally a comma-separated `AUTH_MIDDLEWARE_WHITELIST` environment variable may be used to list path prefixes
    that should be excluded from strict enforcement even when `AUTH_MIDDLEWARE_STRICT=true`. This is useful for test
    environments where the API runs in a separate container and we want to allow certain endpoints to be exercised
    without a token.
    """
    strict_mode = os.getenv('AUTH_MIDDLEWARE_STRICT', 'false').lower() == 'true'
    whitelist_env = os.getenv('AUTH_MIDDLEWARE_WHITELIST')
    path = request.url.path

    # If the path is whitelisted, treat as lenient for this request
    if _is_path_whitelisted(path, whitelist_env):
        strict_for_path = False
    else:
        strict_for_path = strict_mode and path.startswith('/api/')

    # prepare variables used in cleanup paths to avoid reference before assignment warnings
    auth_mw = None
    original_mw_decode = None

    try:
        auth_header = request.headers.get('Authorization') or request.headers.get('authorization')
        if not auth_header:
            # No auth header
            if strict_for_path:
                # In strict mode, protected API routes require a token
                raise HTTPException(status_code=401, detail='Authentication required')
            return await call_next(request)

        # Expect 'Bearer <token>'
        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            if strict_for_path:
                raise HTTPException(status_code=401, detail='Invalid authentication header')
            return await call_next(request)

        token = parts[1]
        try:
            payload = decode_jwt_token(token)
        except Exception as e:
            # Token invalid or expired
            if strict_for_path:
                # Fail closed in strict mode for API routes
                logger.debug(f"Auth middleware: token decode failed: {e}")
                raise HTTPException(status_code=401, detail='Invalid or expired token')
            logger.debug(f"Auth middleware: token decode failed (lenient): {e}")
            return await call_next(request)

        user_id = payload.get('sub')
        if not user_id:
            if strict_for_path:
                raise HTTPException(status_code=401, detail='Token missing subject')
            return await call_next(request)

        # Try to fetch minimal user info from DB (best-effort)
        try:
            db_service = get_database_service()
            if db_service is None:
                raise RuntimeError('Database service not available')
            # Defensive access: database may be attribute or property
            db = getattr(db_service, 'database', None) or getattr(db_service, 'client', None) or db_service

            # Lookup by ObjectId if possible, fall back to string
            try:
                from bson import ObjectId
                query_id = ObjectId(user_id) if ObjectId.is_valid(user_id) else user_id
            except Exception:
                query_id = user_id

            user_doc = None
            try:
                # Motor returns a coroutine for find_one
                maybe_coro = db.users.find_one({"_id": query_id})
                if hasattr(maybe_coro, '__await__'):
                    user_doc = await maybe_coro
                else:
                    user_doc = maybe_coro
            except Exception:
                # Some db layers expose sync API
                try:
                    user_doc = db.users.find_one({"_id": query_id})
                except Exception:
                    user_doc = None

            if user_doc is not None:
                current_user = SimpleNamespace(
                    id=str(user_doc.get('_id')),
                    email=user_doc.get('email'),
                    role=user_doc.get('role')
                )
            else:
                current_user = SimpleNamespace(id=str(user_id), email=None, role=None)

            request.state.current_user = current_user

        except Exception as e:
            # DB not available or lookup failed; set minimal identity from token subject
            logger.debug(f"Auth middleware: DB lookup failed or not available: {e}")
            request.state.current_user = SimpleNamespace(id=str(user_id), email=None, role=None)

    except HTTPException:
        # Re-raise HTTPExceptions so Starlette can convert to responses
        raise
    except Exception as e:
        logger.exception(f"Unexpected error in auth middleware: {e}")
        # Fail open if not strict_for_path
        if strict_for_path:
            raise HTTPException(status_code=401, detail='Authentication failure')

    return await call_next(request)
