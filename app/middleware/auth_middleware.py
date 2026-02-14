from types import SimpleNamespace
from fastapi import Request, HTTPException
import logging
from ocr_engine.config.dependencies import get_database_service
from user_management.auth.auth import decode_jwt_token
import os

logger = logging.getLogger(__name__)


async def auth_middleware(request: Request, call_next):
    """Configurable authentication middleware.

    Behaviour modes controlled by `AUTH_MIDDLEWARE_STRICT` environment variable:
    - Strict (true): for paths starting with /api/, require a valid Bearer token. If token is missing or invalid, respond 401.
    - Lenient (false, default): behave as before (fail-open). Decode token if present and set request.state.current_user when possible.

    This keeps tests and local development permissive while allowing production to enforce stricter verification without changing code.
    """
    strict_mode = os.getenv('AUTH_MIDDLEWARE_STRICT', 'false').lower() == 'true'
    path = request.url.path

    try:
        auth_header = request.headers.get('Authorization') or request.headers.get('authorization')
        if not auth_header:
            # No auth header
            if strict_mode and path.startswith('/api/'):
                # In strict mode, protected API routes require a token
                raise HTTPException(status_code=401, detail='Authentication required')
            return await call_next(request)

        # Expect 'Bearer <token>'
        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            if strict_mode and path.startswith('/api/'):
                raise HTTPException(status_code=401, detail='Invalid authentication header')
            return await call_next(request)

        token = parts[1]
        try:
            payload = decode_jwt_token(token)
        except Exception as e:
            # Token invalid or expired
            if strict_mode and path.startswith('/api/'):
                # Fail closed in strict mode for API routes
                logger.debug(f"Auth middleware: token decode failed: {e}")
                raise HTTPException(status_code=401, detail='Invalid or expired token')
            logger.debug(f"Auth middleware: token decode failed (lenient): {e}")
            return await call_next(request)

        user_id = payload.get('sub')
        if not user_id:
            if strict_mode and path.startswith('/api/'):
                raise HTTPException(status_code=401, detail='Token missing subject')
            return await call_next(request)

        # Try to fetch minimal user info from DB (best-effort)
        try:
            db = get_database_service().database
            user_doc = await db.users.find_one({"_id": user_id})
            if user_doc:
                current_user = SimpleNamespace(
                    id=str(user_doc.get('_id')),
                    email=user_doc.get('email'),
                    role=user_doc.get('role')
                )
            else:
                current_user = SimpleNamespace(id=user_id, email=None, role=None)

            request.state.current_user = current_user

        except Exception as e:
            # DB not available or lookup failed; set minimal identity from token subject
            logger.debug(f"Auth middleware: DB lookup failed or not available: {e}")
            request.state.current_user = SimpleNamespace(id=user_id, email=None, role=None)

    except HTTPException:
        # Re-raise HTTPExceptions so Starlette can convert to responses
        raise
    except Exception as e:
        logger.exception(f"Unexpected error in auth middleware: {e}")
        # Fail open if not strict
        if strict_mode and path.startswith('/api/'):
            raise HTTPException(status_code=401, detail='Authentication failure')

    return await call_next(request)
