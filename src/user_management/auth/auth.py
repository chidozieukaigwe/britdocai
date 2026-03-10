import logging
import os
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext

from ocr_engine.config.dependencies import get_database_service
from ocr_engine.config.factory import get_config
from user_management.models.user_models import UserDB, UserStatus

logger = logging.getLogger("user_management.auth.auth")
config_app_settings = get_config()


# Startup sanity check for JWT configuration. This warns by default and will
# raise only if the environment variable `FAIL_ON_MISSING_JWT_CONFIG` is set
# to "true" (useful for CI/strict runs).
def _jwt_startup_sanity_check():
    try:
        alg = getattr(config_app_settings.api, "algorithm", None)
        secret = getattr(config_app_settings, "secret_key", None)
        secret_present = bool(secret)
        secret_len = len(secret) if secret_present else 0
        if not alg or not secret_present or secret_len < 8:
            msg = f"JWT config issue: algorithm={alg}, secret_present={secret_present}, secret_len={secret_len}"
            if os.getenv("FAIL_ON_MISSING_JWT_CONFIG", "false").lower() == "true":
                logger.critical(msg)
                raise RuntimeError(msg)
            else:
                logger.warning(msg)
    except Exception:
        logger.exception("Error while performing JWT startup sanity check")


# Run the sanity check at module import time (non-fatal unless env forces it)
_jwt_startup_sanity_check()

try:
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)
    # Test bcrypt availability
    pwd_context.hash("test")
    logger.info("BCrypt context initialized successfully")
except Exception as e:
    logger.critical(f"BCrypt not available: {e}", exc_info=True)

# pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{config_app_settings.api_url}/auth/login",
    auto_error=False,  # Important for optional auth in some endpoints
)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plain password against a hashed password"""
    try:
        if not plain_password or not hashed_password:
            logger.warning(
                f"AUTH_ERROR: Empty password or hash provided for verification"
            )
            return False

        result = pwd_context.verify(plain_password, hashed_password)

        logger.debug(
            "Password verification completed",
            extra={"success": result, "action": "password_verify"},
        )

        return result
    except Exception as e:
        logger.error(
            f"Password verification failed: {e}",
            extra={"action": "password_verify_error", "error": str(e)},
        )
        return False


def get_password_hash(password: str) -> str:
    """Generate a bcrypt hashed password from plain password"""
    try:
        if not password:
            logger.error("AUTH_ERROR: Empty password provided for hashing")
            return ""

        hash_result = pwd_context.hash(password)

        logger.debug(
            "Password hash generated successfully",
            extra={
                "action": "password_hash",
                "hash_length": len(hash_result),
            },
        )

        return hash_result

    except Exception as e:
        logger.critical(
            f"Password hashing failed: {e}",
            extra={
                "action": "password_hash_error",
                "error": str(e),
                "security_level": "high",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Password hashing service unavailable",
        )


def create_jwt_token(
    data: dict, expires_delta: Optional[timedelta] = None, token_type: str = "access"
) -> Optional[str]:
    """
    A generic function to create a JWT token.
    Supports: 'access', 'refresh', 'email_verification', 'password_reset'
    """
    try:
        to_encode = data.copy()

        # Set default expiry based on token type
        if expires_delta:
            expire = datetime.now() + expires_delta
        else:
            if token_type == "access":
                expire = datetime.now() + timedelta(
                    minutes=config_app_settings.api.token_expire_minutes
                )
            elif token_type == "refresh":
                expire = datetime.now() + timedelta(
                    days=config_app_settings.api.refresh_token_expire_days
                )
            elif token_type == "email_verification":
                expire = datetime.now() + timedelta(hours=24)
            elif token_type == "password_reset":
                expire = datetime.now() + timedelta(hours=1)
            else:
                expire = datetime.now() + timedelta(minutes=15)  # Default

        to_encode.update(
            {"exp": expire, "type": token_type, "iat": datetime.now()}  # Issued at
        )

        encode_jwt = jwt.encode(
            to_encode,
            config_app_settings.secret_key,
            algorithm=config_app_settings.api.algorithm,
        )

        logger.info(
            f"JWT token created",
            extra={
                "token_type": token_type,
                "expires_at": expire.isoformat(),
                "subject": to_encode.get("sub", "unknown"),
                "action": "jwt_create",
            },
        )

        return encode_jwt

    except Exception as e:
        logger.error(
            f"JWT token creation failed: {e}",
            extra={
                "token_type": token_type,
                "action": "jwt_create_error",
                "error": str(e),
                "security_level": "high",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create JWT token",
        )


def decode_jwt_token(token: str) -> dict:
    """Decode and verify a JWT token. Returns the payload if valid, else raises JTWError"""
    try:
        algorithm = config_app_settings.api.algorithm or "HS256"

        payload = jwt.decode(
            token,
            config_app_settings.secret_key,
            algorithms=[algorithm],  # Use the fixed algorithm
        )

        logger.debug(
            "JWT token decoded successfully",
            extra={
                "subject": payload.get("sub", "unknown"),
                "token_type": payload.get("type", "unknown"),
                "expires_at": datetime.fromtimestamp(payload.get("exp", 0)).isoformat()
                if payload.get("exp")
                else "unknown",
                "algorithm": algorithm,
                "action": "jwt_decode",
            },
        )

        return payload
    except ExpiredSignatureError:
        logger.warning(
            f"JWT token expired",
            extra={"action": "jwt_expired", "security_level": "medium"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except JWTError as e:
        logger.warning(
            f"JWT token invalid: {e}",
            extra={"action": "jwt_invalid", "security_level": "medium"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except Exception as e:
        logger.error(
            f"JWT token decoding failed: {e}",
            extra={
                "action": "jwt_decode_error",
                "error": str(e),
                "security_level": "high",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired JWT token",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db=Depends(get_database_service),
):
    """Return the authenticated user based on bearer token. Does NOT enforce active status.

    This function should only validate the token, ensure the user exists, and return the
    UserDB object. Any checks for whether the user is 'active' should be performed by
    `get_current_active_user` which depends on this function.
    """

    # Fast-path: if AuthParsingMiddleware attached a user object, reuse it to avoid
    # an extra DB lookup. This keeps middleware parsing and dependency semantics
    # consistent while reducing duplicate calls.
    try:
        if request is not None:
            existing_user = getattr(request.state, "user", None) or getattr(
                request.state, "current_user", None
            )
            if existing_user is not None:
                # Return user object attached by middleware - tests may patch this behaviour
                logger.debug("get_current_user: reusing user from request.state")
                return existing_user
    except Exception:
        # Defensive: if state access fails, continue with normal flow
        logger.debug(
            "get_current_user: failed to read request.state.user; falling back to token parsing",
            exc_info=True,
        )

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        logger.warning("No token provided for current user lookup")
        raise credentials_exception

    try:
        from user_management.services.user_service import UserService

        user_service = UserService()

        # Check if token is blacklisted
        if await is_token_blacklisted(token, db=db):
            logger.warning(
                "Blacklisted token used",
                extra={
                    "action": "token_blacklisted",
                    "security_level": "high",
                    "token_prefix": token[:10] + "...",
                },
            )
            raise credentials_exception

        payload = decode_jwt_token(token)
        # Debug: log decoded payload to help diagnose 'user not found' cases
        try:
            logger.info(
                "Decoded JWT payload for current user lookup",
                extra={
                    "sub": payload.get("sub"),
                    "jti": payload.get("jti"),
                    "type": payload.get("type"),
                },
            )
        except Exception:
            logger.debug("Failed to log decoded JWT payload", exc_info=True)

        # Safe preview of the Authorization header and client IP to correlate failing requests
        try:
            auth_header = None
            if request is not None:
                auth_header = request.headers.get("authorization")
            client_ip = None
            try:
                client_ip = (
                    request.client.host if getattr(request, "client", None) else None
                )
            except Exception:
                client_ip = None

            if auth_header:
                # Log only a short, safe prefix of the token to avoid leaking secrets
                logger.info(
                    "Authorization header preview for current user lookup",
                    extra={
                        "auth_header_preview": auth_header[:20] + "...",
                        "client_ip": client_ip,
                    },
                )
        except Exception:
            logger.debug("Failed to log authorization header preview", exc_info=True)
        user_id: str = payload.get("sub")

        if user_id is None:
            logger.warning(
                "Token missing subject claim",
                extra={
                    "action": "token_missing_subject",
                    "security_level": "medium",
                },
            )
            raise credentials_exception

        logger.debug(
            "Fetching user from database",
            extra={
                "user_id": user_id,
                "action": "user_fetch",
            },
        )

        # Fetch user from database
        user = await user_service.get_user_by_id(user_id)

        # Only require that the user exists; do not enforce active status here.
        if user is None:
            logger.warning(
                "user not found",
                extra={
                    "user_id": user_id,
                    "action": "user_not_found",
                    "security_level": "medium",
                },
            )
            raise credentials_exception

        logger.info(
            f"Current user retrieved successfully",
            extra={
                "user_id": user_id,
                "user_email": user.email,
                "user_role": getattr(user, "role", None)
                and getattr(user.role, "value", None),
                "action": "user_retrieved",
            },
        )

        return user
    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Unexpected error getting current user: {e}",
            extra={
                "action": "current_user_error",
                "error": str(e),
                "security_level": "high",
            },
        )
        raise credentials_exception


async def is_token_blacklisted(token: str, db=None) -> bool:
    """Check if a token has been blacklisted"""
    try:
        if db is None:
            logger.error(f"DB parameter is None in token_blacklist_check", extra={})
            raise ValueError("Database connection must be provided")

        # @todo In production, you might want to hash the token before storing/checking
        blacklisted = await db.token_blacklist.find_one({"token": token})

        if blacklisted:
            logger.debug(
                "Token found in blacklist",
                extra={
                    "action": "token_blacklist_check",
                    "jti": blacklisted.get("jti", "unknown"),
                    "reason": blacklisted.get("reason", "unknown"),
                },
            )

        return blacklisted is not None
    except Exception as e:
        logger.error(
            f"Token blacklist check failed: {e}",
            extra={
                "action": "token_blacklist_error",
                "error": str(e),
            },
        )
        # In case of error, assume token is not blacklisted to avoid blocking legitimate users
        return False


async def get_current_active_user(current_user: UserDB = Depends(get_current_user)):
    """Return current user only if their status is ACTIVE.

    The previous implementation compared against the string 'active' which
    fails when user.status is an enum (UserStatus.ACTIVE). Compare against
    the enum member instead to correctly identify active users.
    """
    # If current_user is not provided, raise 401
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        )

    # Correct enum comparison
    try:
        if current_user.status != UserStatus.ACTIVE:
            logger.warning(
                "get_current_active_user: user is not active: %s",
                getattr(current_user, "id", None),
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user"
            )
    except Exception:
        # Defensive: if status attribute is unexpected, raise 401
        logger.exception(
            "get_current_active_user: unexpected status value for user %s",
            getattr(current_user, "id", None),
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user status"
        )

    return current_user
