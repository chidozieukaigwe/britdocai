from types import SimpleNamespace
from fastapi import Request
import logging
from ocr_engine.config.dependencies import get_database_service
from user_management.auth.auth import decode_jwt_token
import os

logger = logging.getLogger(__name__)


async def auth_middleware(request: Request, call_next):
    """Lightweight auth middleware.

    Behavior:
    - If an Authorization: Bearer <token> header is present, attempt to decode it
      and attach a minimal `request.state.current_user` object (best-effort DB lookup).
    - If no token is present or token is invalid, do not block the request; set
      `request.state.current_user` to None and let route-level dependencies enforce
      required auth/active-user semantics.

    This removes the previous global strict/whitelist environment flags and
    keeps middleware responsibility limited to token decoding and attaching
    the identity to the request context.
    """

    # Default: no authenticated user attached
    request.state.current_user = None

    try:
        auth_header = request.headers.get('Authorization') or request.headers.get('authorization')
        if not auth_header:
            # No token present - proceed (fail-open)
            return await call_next(request)

        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            # Malformed header - proceed without user
            logger.debug("Auth middleware: malformed Authorization header")
            return await call_next(request)

        token = parts[1]
        try:
            payload = decode_jwt_token(token)
        except Exception as e:
            # Token invalid or expired - do not block at middleware level
            logger.debug(f"Auth middleware: token decode failed: {e}")
            return await call_next(request)

        user_id = payload.get('sub')
        if not user_id:
            # No subject in token - proceed without user
            logger.debug("Auth middleware: token missing subject claim")
            return await call_next(request)

        # Best-effort DB lookup for minimal user info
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
                    role=user_doc.get('role'),
                    is_active=user_doc.get('is_active', True)
                )
            else:
                current_user = SimpleNamespace(id=str(user_id), email=None, role=None, is_active=False)

            request.state.current_user = current_user

        except Exception as e:
            # DB not available or lookup failed; attach minimal identity from token subject
            logger.debug(f"Auth middleware: DB lookup failed or not available: {e}")
            request.state.current_user = SimpleNamespace(id=str(user_id), email=None, role=None, is_active=False)

    except Exception as e:
        logger.exception(f"Unexpected error in auth middleware: {e}")
        # Do not block requests at middleware level for unexpected errors

    return await call_next(request)
