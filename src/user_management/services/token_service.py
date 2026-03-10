# user_management/services/token_service.py
import asyncio
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Tuple

from fastapi import HTTPException, status
from pymongo.errors import AutoReconnect, WriteError

from ocr_engine.config.factory import get_config
from user_management.auth.auth import create_jwt_token, decode_jwt_token
from user_management.models.tokens import (EmailVerificationToken,
                                           PasswordResetToken)
from user_management.models.user_models import UserDB, UserResponse

logger = logging.getLogger("user_management.services.token")

# Lightweight in-process metrics (counts are per-process; used for CI visibility)
token_insert_attempts_total = 0
token_insert_retries_total = 0
token_insert_failures_total = 0
token_insert_confirm_retries_total = 0
token_insert_upsert_total = 0


class TokenService:
    """Service for generating and validating various types of tokens"""

    def __init__(self, db_service=None):
        """
        Initialize TokenService.

        Args:
            db_service: Optional database service
        """
        self.db_service = db_service
        self.config = get_config()

    async def _get_db(self):
        """Get database instance"""
        from ocr_engine.config.dependencies import get_database_service

        if self.db_service:
            return self.db_service
        return get_database_service()

    async def create_email_verification_token(
        self, user: UserResponse
    ) -> Tuple[str, EmailVerificationToken]:
        """
        Create email verification JWT token and store metadata.

        Args:
            user: UserDB object

        Returns:
            Tuple of (jwt_token, token_model)
        """
        db = await self._get_db()

        # Declare module-level metrics as globals so assignments below are valid
        global token_insert_attempts_total, token_insert_retries_total, token_insert_failures_total, token_insert_confirm_retries_total, token_insert_upsert_total

        try:
            # Generate unique token ID
            token_id = str(uuid.uuid4())

            # Set expiry (24 hours)
            expires_delta = timedelta(hours=24)
            expires_at = datetime.now() + expires_delta

            # Create JWT token with specific claims
            jwt_token = create_jwt_token(
                data={
                    "sub": user.id,
                    "email": user.email,
                    "type": "email_verification",
                    "jti": token_id,
                    "purpose": "email_verification",
                },
                expires_delta=expires_delta,
                token_type="email_verification",
            )

            # Create token model
            token_model = EmailVerificationToken(
                email=user.email,
                token=jwt_token,
                expires_at=expires_at,
                user_id=user.id,
            )

            # Store in database (optional - for tracking)
            insert_doc = token_model.model_dump(by_alias=True)
            # Ensure the JWT ID (jti) claim is persisted to the DB document so
            # idempotent upserts and lookups using jti work as intended.
            insert_doc["jti"] = token_id
            # Debug: log insert keys and jti (do not log token itself)
            try:
                logger.info(
                    "Preparing to insert email verification token",
                    extra={
                        "user_id": user.id,
                        "user_email": user.email,
                        "jti": token_id,
                        "insert_doc_keys": list(insert_doc.keys()),
                    },
                )
            except Exception:
                logger.debug("Failed to log token insert debug info", exc_info=True)
            # Attempt to insert token with a small retry/backoff for transient DB errors
            result = None
            max_attempts = 3
            for attempt in range(1, max_attempts + 1):
                # increment attempt counter
                token_insert_attempts_total += 1
                try:
                    result = await db.email_verification_tokens.insert_one(insert_doc)
                    # Log success with attempt metadata
                    inserted_id = (
                        str(result.inserted_id)
                        if getattr(result, "inserted_id", None)
                        else None
                    )
                    logger.info(
                        "Email verification token stored",
                        extra={
                            "user_id": user.id,
                            "inserted_id": inserted_id,
                            "attempt": attempt,
                            "action": "email_verification_token_stored",
                        },
                    )
                    # Emit a lightweight correlation log that ties the JWT jti -> DB _id -> token prefix
                    try:
                        jwt_prefix = (insert_doc.get("token") or "")[:40]
                        logger.info(
                            "correlation:email_token jti=%s inserted_id=%s jwt_prefix=%s",
                            token_id,
                            inserted_id,
                            jwt_prefix,
                        )
                    except Exception:
                        logger.debug(
                            "Failed to emit email token correlation log", exc_info=True
                        )
                    # Confirm-after-insert: try to read the token several times before proceeding
                    found = None
                    confirm_max = 5
                    for confirm_attempt in range(1, confirm_max + 1):
                        try:
                            found = await db.email_verification_tokens.find_one(
                                {"_id": result.inserted_id}
                            )
                            if found:
                                logger.debug(
                                    "Token found after insert",
                                    extra={
                                        "user_id": user.id,
                                        "inserted_id": inserted_id,
                                        "token_preview": (
                                            insert_doc.get("token") or ""
                                        )[:40]
                                        + "...",
                                    },
                                )
                                break
                            # not found yet - record a confirm retry and backoff
                            token_insert_confirm_retries_total += 1
                            logger.warning(
                                "Token not visible yet after insert (confirm attempt %s/%s)",
                                confirm_attempt,
                                confirm_max,
                                extra={
                                    "user_id": user.id,
                                    "inserted_id": inserted_id,
                                    "confirm_attempt": confirm_attempt,
                                },
                            )
                            logger.info(
                                "metric:token_insert_confirm_retries_total=%s",
                                token_insert_confirm_retries_total,
                            )
                            await asyncio.sleep(0.02 * (2**confirm_attempt))
                        except Exception as _e:
                            logger.warning(
                                "Error while verifying token after insert: %s",
                                _e,
                                extra={
                                    "user_id": user.id,
                                    "confirm_attempt": confirm_attempt,
                                },
                            )
                            await asyncio.sleep(0.02)

                    # If still not found, attempt an upsert by token jti as a fallback
                    if not found:
                        token_insert_upsert_total += 1
                        logger.warning(
                            "Token not visible after confirm attempts; attempting upsert",
                            extra={
                                "user_id": user.id,
                                "inserted_id": inserted_id,
                                "token_id": token_id,
                                "attempt": attempt,
                            },
                        )
                        logger.info(
                            "metric:token_insert_upsert_total=%s",
                            token_insert_upsert_total,
                        )
                        try:
                            # use jti as the canonical idempotency key for tokens
                            await db.email_verification_tokens.replace_one(
                                {"jti": token_id}, insert_doc, upsert=True
                            )
                            # final verification
                            found = await db.email_verification_tokens.find_one(
                                {"jti": token_id}
                            )
                            if found:
                                logger.info(
                                    "Token present after upsert",
                                    extra={
                                        "user_id": user.id,
                                        "token_id": token_id,
                                        "inserted_id": str(found.get("_id")),
                                    },
                                )
                                # Emit correlation log after upsert-confirm
                                try:
                                    jwt_prefix = (insert_doc.get("token") or "")[:40]
                                    logger.info(
                                        "correlation:email_token jti=%s inserted_id=%s jwt_prefix=%s",
                                        token_id,
                                        str(found.get("_id")),
                                        jwt_prefix,
                                    )
                                except Exception:
                                    logger.debug(
                                        "Failed to emit email token correlation log after upsert",
                                        exc_info=True,
                                    )
                            else:
                                token_insert_failures_total += 1
                                logger.error(
                                    "Token still missing after upsert",
                                    extra={"user_id": user.id, "token_id": token_id},
                                )
                                logger.info(
                                    "metric:token_insert_failures_total=%s",
                                    token_insert_failures_total,
                                )
                                raise Exception(
                                    "Token persistence confirmation failed after upsert"
                                )
                        except Exception as _e:
                            logger.exception(
                                "Upsert attempt for email verification token failed: %s",
                                _e,
                            )
                            raise
                    break
                except (WriteError, AutoReconnect) as _e:
                    # increment retry counter and log as metric
                    token_insert_retries_total += 1
                    logger.warning(
                        "Transient DB error inserting email verification token (attempt %s/%s): %s",
                        attempt,
                        max_attempts,
                        _e,
                    )
                    logger.info(
                        "metric:token_insert_retry_total=%s", token_insert_retries_total
                    )
                    if attempt == max_attempts:
                        # increment failure metric and emit final metric line
                        token_insert_failures_total += 1
                        logger.exception(
                            "Failed to insert email verification token into DB for user %s after retries",
                            user.id,
                        )
                        logger.info(
                            "metric:token_insert_failures_total=%s",
                            token_insert_failures_total,
                        )
                        raise
                    # exponential backoff
                    await asyncio.sleep(0.05 * (2**attempt))
                except Exception as _e:
                    logger.exception(
                        "Failed to insert email verification token into DB for user %s",
                        user.id,
                    )
                    raise

            logger.info(
                "Email verification token created",
                extra={
                    "user_id": user.id,
                    "user_email": user.email,
                    "token_id": token_id,
                    "expires_at": expires_at.isoformat(),
                    "action": "email_verification_token_created",
                },
            )
            # Emit attempt metric for CI scraping in logs
            logger.info(
                "metric:token_insert_attempts_total=%s", token_insert_attempts_total
            )
            logger.info(
                "metric:token_insert_retries_total=%s", token_insert_retries_total
            )
            logger.info(
                "metric:token_insert_failures_total=%s", token_insert_failures_total
            )

            return jwt_token, token_model

        except Exception as e:
            logger.error(
                f"Failed to create email verification token: {e}", exc_info=True
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create verification token",
            )

    async def create_password_reset_token(
        self, user: UserResponse
    ) -> Tuple[str, PasswordResetToken]:
        """
        Create password reset JWT token and store metadata.

        Args:
            user: UserDB object

        Returns:
            Tuple of (jwt_token, token_model)
        """
        db = await self._get_db()

        try:
            # Generate unique token ID
            token_id = str(uuid.uuid4())

            # Set expiry (1 hour)
            expires_delta = timedelta(hours=1)
            expires_at = datetime.now() + expires_delta

            # Create JWT token with specific claims
            jwt_token = create_jwt_token(
                data={
                    "sub": user.id,
                    "email": user.email,
                    "type": "password_reset",
                    "jti": token_id,
                    "purpose": "password_reset",
                },
                expires_delta=expires_delta,
                token_type="password_reset",
            )

            # Create token model
            token_model = PasswordResetToken(
                email=user.email,
                token=jwt_token,
                expires_at=expires_at,
                user_id=user.id,
            )

            # Store in database
            await db.password_reset_tokens.insert_one(
                token_model.model_dump(by_alias=True)
            )

            logger.info(
                "Password reset token created",
                extra={
                    "user_id": user.id,
                    "user_email": user.email,
                    "token_id": token_id,
                    "expires_at": expires_at.isoformat(),
                    "action": "password_reset_token_created",
                },
            )

            return jwt_token, token_model

        except Exception as e:
            logger.error(f"Failed to create password reset token: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create password reset token",
            )

    async def validate_email_verification_token(self, token: str) -> Dict[str, Any]:
        """
        Validate email verification JWT token.

        Args:
            token: JWT token string

        Returns:
            Decoded token payload if valid

        Raises:
            HTTPException if token is invalid
        """
        db = await self._get_db()

        try:
            # Decode JWT token
            payload = decode_jwt_token(token)

            # Check token type
            if payload.get("type") != "email_verification":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token type"
                )

            # Check if token exists in database (optional validation)
            token_record = await db.email_verification_tokens.find_one(
                {
                    "token": token,
                    "$or": [{"used_at": {"$exists": False}}, {"used_at": None}],
                }
            )

            if not token_record:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Token not found or already used",
                )

            # Check if token is expired (additional check beyond JWT expiry)
            expires_at = token_record.get("expires_at")
            if expires_at and expires_at < datetime.now():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Token has expired"
                )

            logger.debug(
                "Email verification token validated",
                extra={
                    "user_id": payload.get("sub"),
                    "token_id": payload.get("jti"),
                    "action": "email_verification_token_validated",
                },
            )

            return payload

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to validate email verification token: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid verification token",
            )

    async def validate_password_reset_token(self, token: str) -> Dict[str, Any]:
        """
        Validate password reset JWT token.

        Args:
            token: JWT token string

        Returns:
            Decoded token payload if valid

        Raises:
            HTTPException if token is invalid
        """
        db = await self._get_db()

        try:
            # Decode JWT token
            payload = decode_jwt_token(token)

            # Check token type
            if payload.get("type") != "password_reset":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token type"
                )

            # Check if token exists in database
            token_record = await db.password_reset_tokens.find_one(
                {
                    "token": token,
                    "$or": [{"used_at": {"$exists": False}}, {"used_at": None}],
                }
            )

            if not token_record:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Token not found or already used",
                )

            # Check if token is expired
            expires_at = token_record.get("expires_at")
            if expires_at and expires_at < datetime.now():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="Token has expired"
                )

            logger.debug(
                "Password reset token validated",
                extra={
                    "user_id": payload.get("sub"),
                    "token_id": payload.get("jti"),
                    "action": "password_reset_token_validated",
                },
            )

            return payload

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to validate password reset token: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid password reset token",
            )

    async def mark_email_verification_token_used(self, token: str) -> bool:
        """
        Mark email verification token as used.

        Args:
            token: JWT token string

        Returns:
            True if marked successfully
        """
        db = await self._get_db()

        try:
            result = await db.email_verification_tokens.update_one(
                {"token": token}, {"$set": {"used_at": datetime.now()}}
            )

            if result.modified_count > 0:
                logger.info(
                    "Email verification token marked as used",
                    extra={
                        "token": token[:20] + "...",
                        "action": "email_verification_token_used",
                    },
                )
                return True

            return False

        except Exception as e:
            logger.error(f"Failed to mark verification token as used: {e}")
            return False

    async def mark_password_reset_token_used(self, token: str) -> bool:
        """
        Mark password reset token as used.

        Args:
            token: JWT token string

        Returns:
            True if marked successfully
        """
        db = await self._get_db()

        try:
            result = await db.password_reset_tokens.update_one(
                {"token": token}, {"$set": {"used_at": datetime.now()}}
            )

            if result.modified_count > 0:
                logger.info(
                    "Password reset token marked as used",
                    extra={
                        "token": token[:20] + "...",
                        "action": "password_reset_token_used",
                    },
                )
                return True

            return False

        except Exception as e:
            logger.error(f"Failed to mark reset token as used: {e}")
            return False

    async def revoke_all_user_tokens(self, user_id: str) -> Tuple[int, int]:
        """
        Revoke all active tokens for a user.

        Args:
            user_id: User ID

        Returns:
            Tuple of (verification_tokens_revoked, reset_tokens_revoked)
        """
        db = await self._get_db()

        try:
            now = datetime.now()

            # Revoke email verification tokens
            verification_result = await db.email_verification_tokens.update_many(
                {
                    "user_id": user_id,
                    "$or": [{"used_at": {"$exists": False}}, {"used_at": None}],
                    "expires_at": {"$gt": now},
                },
                {"$set": {"used_at": now}},
            )

            # Revoke password reset tokens
            reset_result = await db.password_reset_tokens.update_many(
                {
                    "user_id": user_id,
                    "$or": [{"used_at": {"$exists": False}}, {"used_at": None}],
                    "expires_at": {"$gt": now},
                },
                {"$set": {"used_at": now}},
            )

            logger.info(
                "All user tokens revoked",
                extra={
                    "user_id": user_id,
                    "verification_tokens": verification_result.modified_count,
                    "reset_tokens": reset_result.modified_count,
                    "action": "user_tokens_revoked",
                },
            )

            return verification_result.modified_count, reset_result.modified_count

        except Exception as e:
            logger.error(f"Failed to revoke user tokens: {e}")
            return 0, 0

    async def cleanup_expired_tokens(self) -> Tuple[int, int]:
        """
        Clean up expired tokens from database.

        Returns:
            Tuple of (verification_tokens_deleted, reset_tokens_deleted)
        """
        db = await self._get_db()

        try:
            now = datetime.now()

            # Delete expired email verification tokens
            verification_result = await db.email_verification_tokens.delete_many(
                {"expires_at": {"$lt": now}}
            )

            # Delete expired password reset tokens
            reset_result = await db.password_reset_tokens.delete_many(
                {"expires_at": {"$lt": now}}
            )

            logger.debug(
                "Expired tokens cleaned up",
                extra={
                    "verification_tokens": verification_result.deleted_count,
                    "reset_tokens": reset_result.deleted_count,
                    "action": "expired_tokens_cleanup",
                },
            )

            return verification_result.deleted_count, reset_result.deleted_count

        except Exception as e:
            logger.error(f"Failed to cleanup expired tokens: {e}")
            return 0, 0


# FastAPI Dependency
def get_token_service() -> TokenService:
    """Dependency injection for TokenService"""
    return TokenService()
