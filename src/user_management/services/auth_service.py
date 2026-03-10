# user_management/services/auth_service.py
import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional, Tuple

from bson import ObjectId
from fastapi import Depends, HTTPException, status
from pymongo.errors import AutoReconnect, WriteError

from ocr_engine.config.factory import get_config

# Optional metrics import - keep auth service functional if metrics unavailable
try:
    from ocr_engine.metrics.auth_metrics import (auth_requests_total,
                                                 auth_token_creation_seconds,
                                                 auth_token_creations_total)
except Exception:  # pragma: no cover - metrics are optional
    auth_requests_total = None
    auth_token_creations_total = None
    auth_token_creation_seconds = None
from user_management.auth.auth import (create_jwt_token, decode_jwt_token,
                                       verify_password)
from user_management.models.tokens import Token
from user_management.models.user_models import UserDB, UserStatus
from user_management.services.user_service import UserService

logger = logging.getLogger("user_management.services.auth")
config_app_settings = get_config()


class AuthService:
    """Production-ready authentication service with comprehensive security features"""

    def __init__(self, db_service=None):
        """
        Initialize AuthService with optional dependency injection.

        Args:
            db_service: Database service instance
        """
        self.db_service = db_service

    async def _get_db(self) -> Any:
        """Get database instance"""
        from ocr_engine.config.dependencies import get_database_service

        if self.db_service is not None:
            return self.db_service
        return get_database_service()

    async def authenticate_user(self, email: str, password: str) -> Optional[UserDB]:
        """
        Authenticate user with comprehensive security measures.

        Args:
            email: User email
            password: Plain text password

        Returns:
            Authenticated UserDB if successful, None otherwise
        """
        db = await self._get_db()

        try:
            logger.info(
                "Authentication attempt",
                extra={"user_email": email, "action": "authentication"},
            )

            user_doc = await db.users.find_one({"email": email.lower()})
            if not user_doc:
                logger.warning("Authentication failed - user not found")
                try:
                    if auth_requests_total:
                        auth_requests_total.labels(outcome="failure").inc()
                except Exception:
                    logger.debug(
                        "Failed to increment auth_requests_total", exc_info=True
                    )
                return None

            # Convert to UserDB
            user = UserService._convert_mongo_doc_to_userdb(user_doc)
            if not user:
                return None

            # Check user status
            if user.status != UserStatus.ACTIVE:
                logger.warning(
                    "Authentication failed - user not active",
                    extra={
                        "user_id": user.id,
                        "status": user.status.value,
                        "security_level": "medium",
                    },
                )
                try:
                    if auth_requests_total:
                        auth_requests_total.labels(outcome="failure").inc()
                except Exception:
                    logger.debug(
                        "Failed to increment auth_requests_total", exc_info=True
                    )
                return None

            # Check account lock
            if self._is_account_locked(user):
                logger.warning(
                    "Account temporarily locked",
                    extra={
                        "user_id": user.id,
                        "login_attempts": user.login_attempts,
                        "security_level": "high",
                    },
                )
                return None

            # Verify password
            if not verify_password(password, user.hashed_password):
                await self._record_failed_login(user.id, db)
                try:
                    if auth_requests_total:
                        auth_requests_total.labels(outcome="failure").inc()
                except Exception:
                    logger.debug(
                        "Failed to increment auth_requests_total", exc_info=True
                    )
                return None

            # Successful authentication
            await self._record_successful_login(user.id, db)

            logger.info(
                "Authentication successful",
                extra={
                    "user_id": user.id,
                    "user_role": user.role.value,
                    "action": "authentication_success",
                },
            )
            try:
                if auth_requests_total:
                    auth_requests_total.labels(outcome="success").inc()
            except Exception:
                logger.debug("Failed to increment auth_requests_total", exc_info=True)

            return user

        except Exception as e:
            logger.error(f"Authentication error: {e}", exc_info=True)
            return None

    def _is_account_locked(self, user: UserDB) -> bool:
        """Check if account is locked due to too many failed attempts"""
        if user.login_attempts < 5:
            return False

        if not user.last_login_attempt:
            return False

        lock_duration = timedelta(hours=1)
        return (datetime.now() - user.last_login_attempt) < lock_duration

    async def _record_failed_login(self, user_id: str, db: Any) -> None:
        """Record failed login attempt"""
        try:
            await db.users.update_one(
                {"_id": ObjectId(user_id)},
                {
                    "$inc": {"login_attempts": 1},
                    "$set": {"last_login_attempt": datetime.now()},
                },
            )
            logger.warning(
                "Failed login attempt recorded",
                extra={"user_id": user_id, "action": "failed_login"},
            )
        except Exception as e:
            logger.error(f"Failed to record login attempt: {e}")

    async def _record_successful_login(self, user_id: str, db: Any) -> None:
        """Record successful login"""
        try:
            await db.users.update_one(
                {"_id": ObjectId(user_id)},
                {
                    "$set": {
                        "login_attempts": 0,
                        "last_login_attempt": None,
                        "last_login": datetime.now(),
                        "updated_at": datetime.now(),
                    }
                },
            )
        except Exception as e:
            logger.error(f"Failed to record successful login: {e}")

    async def create_access_token(self, user_id: str) -> Optional[str]:
        """
        Create JWT access token.

        Args:
            user_id: User ID

        Returns:
            JWT access token
        """
        start = time.time()
        try:
            # Get user permissions
            db = await self._get_db()

            # Get user directly from database
            user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
            if not user_doc:
                logger.error(
                    f"User not found for token creation: {user_id}",
                    extra={"user_id": user_id},
                )
                return None

            # Convert to UserDB to get permissions
            user_db = UserService._convert_mongo_doc_to_userdb(user_doc)
            if not user_db:
                logger.error(
                    "Failed to convert user document to UserDB during token creation",
                    extra={
                        "user_id": user_id,
                        "user_doc_preview": str(dict(list(user_doc.items())[:5])),
                    },
                )
                return None

            # Get permissions
            permissions = user_db.permissions

            access_token_expires = timedelta(
                minutes=config_app_settings.api.token_expire_minutes
            )

            alg = getattr(config_app_settings.api, "algorithm", None)
            secret_present = bool(getattr(config_app_settings, "secret_key", None))
            secret_len = len(config_app_settings.secret_key) if secret_present else 0
            logger.debug(
                "Creating access token",
                extra={
                    "user_id": user_id,
                    "permissions_count": len(permissions or []),
                    "algorithm": alg,
                    "secret_present": secret_present,
                    "secret_len": secret_len,
                },
            )

            token = create_jwt_token(
                data={
                    "sub": user_id,
                    "permissions": [p.value for p in permissions],
                    "type": "access",
                },
                expires_delta=access_token_expires,
                token_type="access",
            )

            logger.info(
                "Access token created",
                extra={
                    "user_id": user_id,
                    "token_preview": token[:32] if token else None,
                },
            )
            # Metrics: record success and latency
            try:
                if auth_token_creations_total:
                    auth_token_creations_total.labels(
                        token_type="access", outcome="success"
                    ).inc()
                if auth_token_creation_seconds:
                    auth_token_creation_seconds.labels("access").observe(
                        time.time() - start
                    )
            except Exception:
                logger.debug("Failed to update auth token metrics", exc_info=True)
            return token

        except Exception as e:
            logger.exception(f"Failed to create access token for user {user_id}: {e}")
            try:
                if auth_token_creations_total:
                    auth_token_creations_total.labels(
                        token_type="access", outcome="failure"
                    ).inc()
                if auth_token_creation_seconds:
                    auth_token_creation_seconds.labels("access").observe(
                        time.time() - start
                    )
            except Exception:
                logger.debug(
                    "Failed to update auth token failure metrics", exc_info=True
                )
            return None

    async def create_refresh_token(self, user_id: str) -> Tuple[str, str]:
        """
        Create refresh token with rotation support.

        Args:
            user_id: User ID

        Returns:
            Tuple of (refresh_token, jti)
        """
        db = await self._get_db()

        start = time.time()
        try:
            # Generate unique identifier
            jti = str(uuid.uuid4())
            refresh_token_expires = timedelta(
                days=config_app_settings.api.refresh_token_expire_days
            )

            # Create token
            refresh_token = create_jwt_token(
                data={"sub": user_id, "jti": jti, "type": "refresh"},
                expires_delta=refresh_token_expires,
                token_type="refresh",
            )

            # Store in database
            refresh_token_doc = {
                "jti": jti,
                "user_id": user_id,
                "expires_at": datetime.now() + refresh_token_expires,
                "created_at": datetime.now(),
                "revoked": False,
            }

            # Insert refresh token with small retry/backoff for transient errors
            max_attempts = 3
            for attempt in range(1, max_attempts + 1):
                try:
                    result = await db.refresh_tokens.insert_one(refresh_token_doc)
                    inserted_id = (
                        str(result.inserted_id)
                        if getattr(result, "inserted_id", None)
                        else None
                    )
                    logger.debug(
                        "Refresh token created",
                        extra={
                            "user_id": user_id,
                            "jti": jti,
                            "inserted_id": inserted_id,
                        },
                    )
                    try:
                        if auth_token_creations_total:
                            auth_token_creations_total.labels(
                                token_type="refresh", outcome="success"
                            ).inc()
                        if auth_token_creation_seconds:
                            auth_token_creation_seconds.labels("refresh").observe(
                                time.time() - start
                            )
                    except Exception:
                        logger.debug(
                            "Failed to update refresh token metrics", exc_info=True
                        )
                    # Emit correlation log tying refresh token jti -> DB _id -> token prefix
                    try:
                        logger.info(
                            "correlation:refresh_token jti=%s inserted_id=%s jwt_prefix=%s",
                            jti,
                            inserted_id,
                            refresh_token[:40],
                        )
                    except Exception:
                        logger.debug(
                            "Failed to emit refresh token correlation log",
                            exc_info=True,
                        )
                    break
                except (WriteError, AutoReconnect) as _e:
                    logger.warning(
                        "Transient DB error inserting refresh token (attempt %s/%s) for %s: %s",
                        attempt,
                        max_attempts,
                        user_id,
                        _e,
                    )
                    if attempt == max_attempts:
                        logger.exception(
                            "Failed to insert refresh token for %s after retries",
                            user_id,
                        )
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Failed to create refresh token",
                        )
                    await asyncio.sleep(0.05 * (2**attempt))

            return refresh_token, jti

        except Exception as e:
            logger.error(f"Failed to create refresh token: {e}")
            try:
                if auth_token_creations_total:
                    auth_token_creations_total.labels(
                        token_type="refresh", outcome="failure"
                    ).inc()
                if auth_token_creation_seconds:
                    auth_token_creation_seconds.labels("refresh").observe(
                        time.time() - start
                    )
            except Exception:
                logger.debug(
                    "Failed to update refresh token failure metrics", exc_info=True
                )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create refresh token",
            )

    async def create_tokens(self, user_id: str) -> Token:
        """
        Create both access and refresh tokens.

        Args:
            user_id: User ID

        Returns:
            Token object with both tokens
        """
        try:
            access_token = await self.create_access_token(user_id)
            refresh_token, jti = await self.create_refresh_token(user_id)

            # Fail fast with a clear error if access token generation returned None
            if not access_token:
                logger.error(
                    "Access token generation returned None for user %s", user_id
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to create authentication tokens: access token generation failed",
                )

            return Token(
                access_token=access_token,
                refresh_token=refresh_token,
                token_type="bearer",
            )

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to create tokens: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create authentication tokens",
            )

    async def refresh_tokens(self, refresh_token: str) -> Token:
        """
        Refresh access token using refresh token with rotation.

        Args:
            refresh_token: Valid refresh token

        Returns:
            New Token object
        """
        db = await self._get_db()

        try:
            # Decode and validate refresh token
            payload = decode_jwt_token(refresh_token)

            if payload.get("type") != "refresh":
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid token type",
                )

            user_id = payload.get("sub")
            jti = payload.get("jti")

            if not user_id or not jti:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid token payload",
                )

            # Check token validity in database
            token_record = await db.refresh_tokens.find_one(
                {"jti": jti, "revoked": False, "user_id": user_id}
            )

            if not token_record or token_record["expires_at"] < datetime.now():
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Refresh token invalid or expired",
                )

            # Revoke used token (rotation)
            await db.refresh_tokens.update_one(
                {"jti": jti}, {"$set": {"revoked": True, "revoked_at": datetime.now()}}
            )

            # Create new tokens
            return await self.create_tokens(user_id)

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Token refresh failed: {e}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Failed to refresh tokens",
            )

    async def revoke_refresh_token(self, jti: str) -> bool:
        """
        Revoke a specific refresh token.

        Args:
            jti: JWT ID of the token to revoke

        Returns:
            True if revoked, False otherwise
        """
        db = await self._get_db()

        try:
            result = await db.refresh_tokens.update_one(
                {"jti": jti, "revoked": False},
                {"$set": {"revoked": True, "revoked_at": datetime.now()}},
            )

            if result.modified_count > 0:
                logger.info("Refresh token revoked", extra={"jti": jti})
                return True

            return False

        except Exception as e:
            logger.error(f"Failed to revoke refresh token: {e}")
            return False

    async def revoke_all_user_tokens(self, user_id: str) -> int:
        """
        Revoke all refresh tokens for a user.

        Args:
            user_id: User ID

        Returns:
            Number of tokens revoked
        """
        db = await self._get_db()

        try:
            result = await db.refresh_tokens.update_many(
                {"user_id": user_id, "revoked": False},
                {"$set": {"revoked": True, "revoked_at": datetime.now()}},
            )

            logger.info(
                f"Revoked {result.modified_count} user tokens",
                extra={"user_id": user_id},
            )

            return result.modified_count

        except Exception as e:
            logger.error(f"Failed to revoke user tokens: {e}")
            return 0

    async def blacklist_token(self, token: str, reason: str = "manual") -> bool:
        """
        Blacklist a token for immediate invalidation.

        Args:
            token: Token to blacklist
            reason: Reason for blacklisting

        Returns:
            True if blacklisted, False otherwise
        """
        db = await self._get_db()

        try:
            payload = decode_jwt_token(token)

            blacklist_doc = {
                "jti": payload.get("jti", str(uuid.uuid4())),
                "token": token,  # In production, hash this
                "expires_at": datetime.fromtimestamp(payload["exp"]),
                "blacklisted_at": datetime.now(),
                "reason": reason,
            }

            await db.token_blacklist.insert_one(blacklist_doc)

            logger.info(
                "Token blacklisted",
                extra={"jti": blacklist_doc["jti"], "reason": reason},
            )

            return True

        except Exception as e:
            logger.error(f"Failed to blacklist token: {e}")
            return False


# FastAPI Dependencies
def get_auth_service() -> AuthService:
    """Dependency injection for AuthService"""
    return AuthService()


async def get_current_auth_service(
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthService:
    """Get current AuthService instance"""
    return auth_service
