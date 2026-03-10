import logging
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from ocr_engine.config.factory import get_config
from user_management.auth.auth import (decode_jwt_token,
                                       get_current_active_user,
                                       get_current_user)
from user_management.exceptions import (UserAlreadyExistsError,
                                        UserValidationError)
from user_management.models.tokens import Token
from user_management.models.user_models import (UserCreate, UserDB,
                                                UserResponse, UserRole,
                                                UserStatus, UserUpdate)
from user_management.services.auth_service import AuthService, get_auth_service
from user_management.services.email_service import (EmailService,
                                                    get_email_service)
from user_management.services.token_service import (TokenService,
                                                    get_token_service)
from user_management.services.user_service import UserService, get_user_service

logger = logging.getLogger("user_management.api.v1.auth")
config_app_settings = get_config()

router = APIRouter()


# Authentication Endpoints
@router.post("/login", response_model=Token)
async def login(
    email: str = Body(..., description="User email"),
    password: str = Body(..., description="User password"),
    auth_service: AuthService = Depends(get_auth_service),
):
    """
    Authenticate user and return JWT tokens.
    """
    # Authenticate user
    user = await auth_service.authenticate_user(email, password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    # Create tokens
    try:
        return await auth_service.create_tokens(user.id)
    except HTTPException:
        # Preserve intentional HTTPExceptions
        raise
    except Exception as e:
        logger.exception(
            "Token creation failed for user %s", getattr(user, "id", "unknown")
        )
        raise


@router.post("/refresh", response_model=Token)
async def refresh_token(
    refresh_token: str = Body(..., embed=True, description="Refresh token"),
    auth_service: AuthService = Depends(get_auth_service),
):
    """
    Refresh access token using refresh token.
    """
    return await auth_service.refresh_tokens(refresh_token)


@router.post("/logout")
async def logout(
    current_user=Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
):
    """
    Logout user by revoking all refresh tokens.
    """
    revoked_count = await auth_service.revoke_all_user_tokens(current_user.id)
    return {
        "message": f"Logged out successfully. {revoked_count} tokens revoked.",
        "user_id": current_user.id,
    }


# User Management Endpoints
@router.post(
    "/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED
)
async def register_user(
    user_create: UserCreate,
    user_service: UserService = Depends(get_user_service),
    email_service: EmailService = Depends(get_email_service),
    token_service: TokenService = Depends(get_token_service),
):
    """
    Register a new user and send verification email.
    """
    try:
        # Create user
        user = await user_service.create_user(user_create)

        # Generate verification token
        try:
            (
                verification_token,
                token_model,
            ) = await token_service.create_email_verification_token(user)
        except Exception:
            logger.exception(
                "Failed creating verification token for user %s",
                getattr(user, "email", "unknown"),
            )
            raise
        # Debug: confirm token persisted in DB (use jti from JWT, do not log token value)
        try:
            payload = decode_jwt_token(verification_token)
            token_jti = payload.get("jti")
            try:
                db = await token_service._get_db()
                token_doc = await db.email_verification_tokens.find_one(
                    {"jti": token_jti}
                )
                if token_doc:
                    # Log presence and keys only (avoid logging token string)
                    logger.info(
                        "Post-insert token check",
                        extra={
                            "user_id": getattr(user, "id", None),
                            "user_email": getattr(user, "email", None),
                            "token_jti": token_jti,
                            "token_inserted_id": str(token_doc.get("_id"))
                            if token_doc.get("_id")
                            else None,
                            "token_doc_keys": list(token_doc.keys()),
                        },
                    )
                else:
                    logger.warning(
                        "Post-insert token check: token not found",
                        extra={
                            "user_id": getattr(user, "id", None),
                            "user_email": getattr(user, "email", None),
                            "token_jti": token_jti,
                        },
                    )
            except Exception:
                logger.exception(
                    "Failed to perform post-insert token DB check for user %s",
                    getattr(user, "email", "unknown"),
                )
        except Exception:
            logger.debug(
                "Failed to decode verification token for post-insert debug; skipping token DB check",
                exc_info=True,
            )
        # Debug: confirm user persisted in DB after creation
        try:
            fetched_after_create = await user_service.get_user_by_id(user.id)
            logger.info(
                "Post-create user persistence check",
                extra={
                    "user_id": getattr(user, "id", None),
                    "user_email": getattr(user, "email", None),
                    "user_found_in_db": bool(fetched_after_create),
                },
            )
        except Exception:
            logger.exception(
                "Failed to perform post-create user persistence check for %s",
                getattr(user, "email", "unknown"),
            )

        # Build verification URL
        verification_url = f"{config_app_settings.frontend_url}/verify-email?token={verification_token}"

        # Send verification email
        try:
            await email_service.send_verification_email(
                to_email=str(user.email),
                full_name=user.full_name,
                verification_token=verification_token,
                verification_url=verification_url,
            )
        except Exception:
            logger.exception(
                "Failed sending verification email to %s",
                getattr(user, "email", "unknown"),
            )
            raise

        logger.info(
            "User registered and verification email sent",
            extra={
                "user_id": user.id,
                "user_email": user.email,
                "action": "user_registered",
            },
        )

        return user

    except (UserValidationError, UserAlreadyExistsError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Registration error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration failed",
        )


@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(current_user=Depends(get_current_active_user)):
    """
    Get current user profile.
    """
    return UserResponse.from_user_db(current_user)


@router.put("/me", response_model=UserResponse)
async def update_current_user(
    user_update: UserUpdate,
    user_service: UserService = Depends(get_user_service),
    current_user=Depends(get_current_active_user),
):
    """
    Update current user profile.
    """
    updated_user = await user_service.update_user(
        current_user.id, user_update.model_dump(exclude_unset=True)
    )
    if not updated_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    return updated_user


@router.post("/verify-email")
async def verify_email(
    token: str = Body(..., embed=True, description="Email verification token"),
    token_service: TokenService = Depends(get_token_service),
    user_service: UserService = Depends(get_user_service),
):
    """
    Verify email using token.
    """
    try:
        # Validate token
        payload = await token_service.validate_email_verification_token(token)
        user_id = payload.get("sub")

        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token"
            )

        # Debug logging: record token payload and attempt to fetch user for troubleshooting
        try:
            logger.info("Email verification payload", extra={"payload": payload})
            fetched_user = await user_service.get_user_by_id(user_id)
            logger.info(
                "Email verification: fetched user",
                extra={"user_found": bool(fetched_user), "user_id": user_id},
            )
        except Exception:
            logger.exception(
                "Error while fetching user during verification debug logging"
            )

        # Mark token as used
        await token_service.mark_email_verification_token_used(token)

        # Verify user email
        success = await user_service.verify_user_email(user_id)

        if not success:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User not found or already verified",
            )

        logger.info(
            "Email verified successfully",
            extra={"user_id": user_id, "action": "email_verified"},
        )

        return {"message": "Email verified successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Email verification error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email verification failed"
        )


@router.post("/reset-password")
async def reset_password(
    token: str = Body(..., description="Password reset token"),
    new_password: str = Body(..., description="New password"),
    token_service: TokenService = Depends(get_token_service),
    user_service: UserService = Depends(get_user_service),
):
    """
    Reset password using token.
    """
    try:
        # Validate token
        payload = await token_service.validate_password_reset_token(token)
        user_id = payload.get("sub")

        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid token"
            )

        # Mark token as used
        await token_service.mark_password_reset_token_used(token)

        # Reset password
        success = await user_service.reset_user_password(user_id, new_password)

        if not success:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to reset password",
            )

        # Revoke all user tokens for security
        await token_service.revoke_all_user_tokens(user_id)

        logger.info(
            "Password reset successfully",
            extra={"user_id": user_id, "action": "password_reset_completed"},
        )

        return {"message": "Password reset successfully"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Password reset error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Password reset failed"
        )


@router.post("/forgot-password")
async def forgot_password(
    request_data: dict = Body(..., description="Request data with email"),
    user_service: UserService = Depends(get_user_service),
    email_service: EmailService = Depends(get_email_service),
    token_service: TokenService = Depends(get_token_service),
):
    """
    Request password reset email.
    """
    try:
        email = request_data.get("email")
        if not email:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Email is required",
            )

        # Get user by email
        user = await user_service.get_user_by_email(email)
        if not user:
            # Don't reveal if user exists for security
            logger.debug(
                "Password reset requested for non-existent email",
                extra={"email": email, "action": "password_reset_requested"},
            )
            return {"message": "If the email exists, a reset link has been sent"}

        # Generate reset token
        reset_token, token_model = await token_service.create_password_reset_token(user)

        # Build reset URL
        reset_url = (
            f"{config_app_settings.frontend_url}/reset-password?token={reset_token}"
        )

        # Send reset email
        await email_service.send_password_reset_email(
            to_email=str(user.email),
            full_name=user.full_name,
            reset_token=reset_token,
            reset_url=reset_url,
        )

        logger.info(
            "Password reset email sent",
            extra={
                "user_id": user.id,
                "user_email": user.email,
                "action": "password_reset_email_sent",
            },
        )

        return {"message": "Password reset email sent"}

    except HTTPException:
        # Re-raise HTTP exceptions (these are intentional error responses)
        raise
    except Exception as e:
        logger.error(f"Password reset request error: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process password reset request",
        )
