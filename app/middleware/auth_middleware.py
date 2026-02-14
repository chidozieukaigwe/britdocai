from types import SimpleNamespace
from fastapi import Request
import logging
from ocr_engine.config.dependencies import get_database_service
from user_management.auth.auth import decode_jwt_token

logger = logging.getLogger(__name__)


async def auth_middleware(request: Request, call_next):
    """Simple middleware that extracts a Bearer token from Authorization header,
    decodes it (without enforcing expiry here) and sets request.state.current_user
    to a lightweight object with at least an `id` attribute. This allows downstream
    middleware (like api_quota_middleware) to access the current user without
    depending on FastAPI dependencies.

    Behaviour:
    - If Authorization header missing or invalid: leave request.state.current_user unset (None) and pass-through.
    - If token decodes and DB lookup succeeds: set request.state.current_user to SimpleNamespace(id=..., role=..., email=...)
    - Any errors are logged and the request is allowed (fail-open) to avoid blocking traffic.
    """
    try:
        auth_header = request.headers.get('Authorization') or request.headers.get('authorization')
        if not auth_header:
            return await call_next(request)

        # Expect 'Bearer <token>'
        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            return await call_next(request)

        token = parts[1]
        try:
            payload = decode_jwt_token(token)
        except Exception as e:
            # decode_jwt_token will raise HTTPException on invalid/expired tokens; we fail-open here
            logger.debug(f"Auth middleware: token decode failed: {e}")
            return await call_next(request)

        user_id = payload.get('sub')
        if not user_id:
            return await call_next(request)

        # Try to fetch minimal user info from DB (best-effort)
        try:
            db = get_database_service().database
            user_doc = await db.users.find_one({"_id": user_id})
            if user_doc:
                # Build lightweight object
                current_user = SimpleNamespace(
                    id=str(user_doc.get('_id')),
                    email=user_doc.get('email'),
                    role=user_doc.get('role')
                )
            else:
                # If user not found, still set id from token to allow quota middleware to use it
                current_user = SimpleNamespace(id=user_id, email=None, role=None)

            request.state.current_user = current_user

        except Exception as e:
            # DB not available or lookup failed; set minimal identity from token subject
            logger.debug(f"Auth middleware: DB lookup failed or not available: {e}")
            request.state.current_user = SimpleNamespace(id=user_id, email=None, role=None)

    except Exception as e:
        logger.exception(f"Unexpected error in auth middleware: {e}")
        # Fail open

    return await call_next(request)

