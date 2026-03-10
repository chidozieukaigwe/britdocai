# user_management/services/user_service.py
import asyncio
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import Depends, HTTPException, status
from pymongo.errors import AutoReconnect, DuplicateKeyError, WriteError

from ocr_engine.config.dependencies import get_database_service
from user_management.auth.auth import get_password_hash, verify_password
from user_management.exceptions.user_already_exists_error import \
    UserAlreadyExistsError
from user_management.exceptions.user_validation_error import \
    UserValidationError
from user_management.models.permissions import ROLE_PERMISSIONS, Permission
from user_management.models.user_models import (UserCreate, UserDB,
                                                UserRegistrationResponse,
                                                UserResponse, UserRole,
                                                UserStatus, UserUpdate)

logger = logging.getLogger("user_management.services.user")


class UserService:
    """Production-ready user management service with dependency injection support"""

    def __init__(self, db_service=None):
        """
        Initialize UserService with optional dependency injection.

        Args:
            db_service: Database service instance. If None, will be obtained via dependency.
        """
        self.db_service = db_service

    async def _get_db(self) -> Any:
        """Get database instance, using injected service or dependency"""
        if self.db_service is not None:
            return self.db_service
        return get_database_service()

    @staticmethod
    def _convert_mongo_doc_to_userdb(mongo_doc: Dict[str, Any]) -> Optional[UserDB]:
        """Safely convert MongoDB document to UserDB model with validation"""
        if not mongo_doc:
            logger.debug("Empty MongoDB document provided for conversion")
            return None

        try:
            doc_copy = mongo_doc.copy()

            # Handle MongoDB ObjectId
            if "_id" in doc_copy:
                doc_copy["id"] = str(doc_copy["_id"])
                del doc_copy["_id"]
            elif "id" not in doc_copy:
                logger.warning("MongoDB document missing identifier field")
                return None

            # Convert string dates to datetime objects
            datetime_fields = [
                "created_at",
                "updated_at",
                "last_login",
                "last_login_attempt",
            ]

            for field in datetime_fields:
                if field in doc_copy and isinstance(doc_copy[field], str):
                    try:
                        if "Z" in doc_copy[field]:
                            doc_copy[field] = datetime.fromisoformat(
                                doc_copy[field].replace("Z", "+00:00")
                            )
                        else:
                            doc_copy[field] = datetime.fromisoformat(doc_copy[field])
                    except (ValueError, AttributeError):
                        logger.debug(f"Could not parse datetime field: {field}")

            # FIXED: Better role conversion
            if "role" in doc_copy:
                role_value = doc_copy["role"]

                if isinstance(role_value, UserRole):
                    # Already an enum, keep as-is
                    doc_copy["role"] = role_value
                elif isinstance(role_value, str):
                    # Convert string to enum
                    role_lower = role_value.lower()

                    # Map common variations
                    if role_lower in ["admin", "administrator", "superadmin"]:
                        doc_copy["role"] = UserRole.ADMIN
                    elif role_lower in ["internal", "staff", "employee", "operator"]:
                        doc_copy["role"] = UserRole.INTERNAL
                    elif role_lower in [
                        "end_user",
                        "enduser",
                        "user",
                        "client",
                        "customer",
                    ]:
                        doc_copy["role"] = UserRole.END_USER
                    else:
                        # Try direct enum conversion as fallback
                        try:
                            doc_copy["role"] = UserRole(role_value.upper())
                        except ValueError:
                            logger.warning(
                                f"Invalid role value '{role_value}', defaulting to END_USER"
                            )
                            doc_copy["role"] = UserRole.END_USER
                else:
                    logger.warning(
                        f"Role is neither string nor enum: {type(role_value)}, defaulting to END_USER"
                    )
                    doc_copy["role"] = UserRole.END_USER

            # FIXED: Better status conversion
            if "status" in doc_copy:
                status_value = doc_copy["status"]

                if isinstance(status_value, UserStatus):
                    doc_copy["status"] = status_value
                elif isinstance(status_value, str):
                    status_lower = status_value.lower()

                    if status_lower in ["active", "activated", "verified", "enabled"]:
                        doc_copy["status"] = UserStatus.ACTIVE
                    elif status_lower in [
                        "pending",
                        "unverified",
                        "waiting",
                        "inactive",
                    ]:
                        doc_copy["status"] = UserStatus.PENDING
                    elif status_lower in ["suspended", "banned", "locked", "disabled"]:
                        doc_copy["status"] = UserStatus.SUSPENDED
                    elif status_lower in ["deleted", "removed", "archived"]:
                        doc_copy["status"] = UserStatus.DELETED
                    else:
                        try:
                            doc_copy["status"] = UserStatus(status_value.upper())
                        except ValueError:
                            logger.warning(
                                f"Invalid status value '{status_value}', defaulting to PENDING"
                            )
                            doc_copy["status"] = UserStatus.PENDING
                else:
                    logger.warning(
                        f"Status is neither string nor enum: {type(status_value)}, defaulting to PENDING"
                    )
                    doc_copy["status"] = UserStatus.PENDING

            # Ensure email_verified is boolean
            if "email_verified" in doc_copy:
                if isinstance(doc_copy["email_verified"], str):
                    doc_copy["email_verified"] = doc_copy["email_verified"].lower() in [
                        "true",
                        "1",
                        "yes",
                        "t",
                        "y",
                    ]
                elif isinstance(doc_copy["email_verified"], int):
                    doc_copy["email_verified"] = bool(doc_copy["email_verified"])

            # Create UserDB instance
            return UserDB(**doc_copy)

        except Exception as e:
            logger.error(
                f"Failed to convert MongoDB document to UserDB: {e}", exc_info=True
            )
            return None

    # Update the UserService.create_user method in user_service.py
    async def create_user(self, user_create: UserCreate) -> UserResponse:
        """
        Create a new user with comprehensive validation and audit logging.

        Args:
            user_create: User creation data

        Returns:
            UserResponse with user details
        """
        db = await self._get_db()

        try:
            logger.info(
                "User creation initiated",
                extra={"user_email": user_create.email, "action": "user_creation"},
            )

            # Email normalization and validation
            normalized_email = str(user_create.email).lower().strip()
            if not normalized_email:
                raise UserValidationError("Email is required")

            # Check for existing user
            existing_user = await db.users.find_one({"email": normalized_email})
            if existing_user:
                logger.warning(
                    "User creation failed - email already exists",
                    extra={
                        "user_email": normalized_email,
                        "action": "user_creation_failed",
                    },
                )
                raise UserAlreadyExistsError(
                    f"User with email {normalized_email} already exists"
                )

            # Password validation
            if not user_create.password:
                raise UserValidationError("Password is required")

            if len(user_create.password) < 8:
                raise UserValidationError("Password must be at least 8 characters")

            if user_create.password.isnumeric():
                raise UserValidationError("Password must contain letters and numbers")

            if user_create.password.isalpha():
                raise UserValidationError("Password must contain letters and numbers")

            # Hash password
            hashed_password = get_password_hash(user_create.password)

            # Prepare user document
            now = datetime.now()
            user_data = {
                "email": normalized_email,
                "full_name": user_create.full_name.strip(),
                "company": user_create.company.strip() if user_create.company else "",
                "role": user_create.role.value,
                "hashed_password": hashed_password,
                "status": UserStatus.PENDING.value,
                "created_at": now,
                "updated_at": now,
                "email_verified": False,
                "last_login": None,
                "last_login_attempt": None,
                "login_attempts": 0,
                "quota_limit": 100,
                "current_usage": 0,
            }

            # Insert user with a small retry/backoff to tolerate transient DB drop/reconnect races
            result = None
            max_attempts = 3
            for attempt in range(1, max_attempts + 1):
                try:
                    result = await db.users.insert_one(user_data)
                    user_id = str(result.inserted_id)
                    break
                except (WriteError, AutoReconnect) as _e:
                    logger.warning(
                        "Transient DB error inserting user (attempt %s/%s) for %s: %s",
                        attempt,
                        max_attempts,
                        normalized_email,
                        _e,
                    )
                    if attempt == max_attempts:
                        logger.exception(
                            "Failed to insert user %s after retries", normalized_email
                        )
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Failed to create user",
                        )
                    await asyncio.sleep(0.05 * (2**attempt))
                except Exception as _e:
                    logger.exception(
                        "Unexpected error inserting user %s: %s", normalized_email, _e
                    )
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to create user",
                    )

            logger.info(
                "User created successfully",
                extra={
                    "user_id": user_id,
                    "user_email": normalized_email,
                    "action": "user_creation_success",
                },
            )

            # Retrieve and return created user as UserResponse
            user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
            if not user_doc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to retrieve created user",
                )

            user_db = self._convert_mongo_doc_to_userdb(user_doc)
            if not user_db:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to convert user document",
                )

            return UserResponse.from_user_db(user_db)

        except (UserValidationError, UserAlreadyExistsError):
            raise
        except DuplicateKeyError:
            logger.error(
                "Duplicate key error during user creation",
                extra={
                    "user_email": user_create.email,
                    "action": "user_creation_duplicate",
                },
            )
            raise UserAlreadyExistsError(
                f"User with email {user_create.email} already exists"
            )
        except Exception as e:
            logger.error(f"Unexpected error during user creation: {e}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create user",
            )

    async def get_user_by_id(self, user_id: str) -> Optional[UserResponse]:
        """
        Get user by ID with proper validation and error handling.

        Args:
            user_id: User ID to retrieve

        Returns:
            UserResponse if found, None otherwise
        """
        db = await self._get_db()

        try:
            # Validate user_id
            if not user_id or not ObjectId.is_valid(user_id):
                logger.debug("Invalid user ID format", extra={"user_id": user_id})
                return None

            # Retrieve user
            user_doc = await db.users.find_one({"_id": ObjectId(user_id)})
            if not user_doc:
                logger.debug("User not found by ID", extra={"user_id": user_id})
                return None

            # Convert and return
            user_db = self._convert_mongo_doc_to_userdb(user_doc)
            if user_db:
                return UserResponse.from_user_db(user_db)

            return None

        except Exception as e:
            logger.error(
                f"Error retrieving user by ID: {e}", extra={"user_id": user_id}
            )
            return None

    async def get_user_by_email(self, email: str) -> Optional[UserResponse]:
        """
        Get user by email with proper validation.

        Args:
            email: Email address to search for

        Returns:
            UserResponse if found, None otherwise
        """
        db = await self._get_db()

        try:
            if not email:
                return None

            normalized_email = email.lower().strip()
            user_doc = await db.users.find_one({"email": normalized_email})

            if not user_doc:
                return None

            user_db = self._convert_mongo_doc_to_userdb(user_doc)
            if user_db:
                return UserResponse.from_user_db(user_db)

            return None

        except Exception as e:
            logger.error(f"Error retrieving user by email: {e}", extra={"email": email})
            return None

    async def update_user(
        self, user_id: str, user_update: Dict[str, Any]
    ) -> Optional[UserResponse]:
        """
        Update user information with proper validation.

        Args:
            user_id: User ID to update
            user_update: Dictionary of fields to update

        Returns:
            Updated UserResponse if successful, None otherwise
        """
        db = await self._get_db()

        try:
            # Validate user_id
            if not user_id or not ObjectId.is_valid(user_id):
                raise UserValidationError("Invalid user ID")

            # Prepare update data
            update_data = {k: v for k, v in user_update.items() if v is not None}
            if not update_data:
                raise UserValidationError("No valid fields to update")

            # Add updated timestamp
            update_data["updated_at"] = datetime.now()

            # Perform update
            result = await db.users.update_one(
                {"_id": ObjectId(user_id)}, {"$set": update_data}
            )

            if result.modified_count == 0:
                logger.warning("No user found to update", extra={"user_id": user_id})
                return None

            # Retrieve and return updated user
            return await self.get_user_by_id(user_id)

        except Exception as e:
            logger.error(f"Error updating user: {e}", extra={"user_id": user_id})
            raise

    async def update_user_status(
        self, user_id: str, status: UserStatus, reason: Optional[str] = None
    ) -> bool:
        """
        Update user status with audit logging.

        Args:
            user_id: User ID to update
            status: New user status
            reason: Optional reason for status change

        Returns:
            True if update successful, False otherwise
        """
        db = await self._get_db()

        try:
            result = await db.users.update_one(
                {"_id": ObjectId(user_id)},
                {"$set": {"status": status.value, "updated_at": datetime.now()}},
            )

            if result.modified_count > 0:
                logger.info(
                    "User status updated",
                    extra={
                        "user_id": user_id,
                        "status": status.value,
                        "reason": reason,
                        "action": "user_status_update",
                    },
                )
                return True

            return False

        except Exception as e:
            logger.error(f"Error updating user status: {e}", extra={"user_id": user_id})
            return False

    async def verify_user_email(self, user_id: str) -> bool:
        """
        Mark user email as verified.

        Args:
            user_id: User ID to verify

        Returns:
            True if successful, False otherwise
        """
        db = await self._get_db()

        try:
            result = await db.users.update_one(
                {"_id": ObjectId(user_id)},
                {
                    "$set": {
                        "email_verified": True,
                        "status": UserStatus.ACTIVE.value,
                        "updated_at": datetime.now(),
                    }
                },
            )

            if result.modified_count > 0:
                logger.info(
                    "User email verified",
                    extra={"user_id": user_id, "action": "email_verification"},
                )
                return True

            return False

        except Exception as e:
            logger.error(f"Error verifying user email: {e}", extra={"user_id": user_id})
            return False

    async def update_user_usage(self, user_id: str, pages_processed: int) -> bool:
        """
        Update user usage quota.

        Args:
            user_id: User ID
            pages_processed: Number of pages processed

        Returns:
            True if update successful, False otherwise
        """
        db = await self._get_db()

        try:
            if pages_processed <= 0:
                return True

            result = await db.users.update_one(
                {"_id": ObjectId(user_id)},
                {
                    "$set": {"updated_at": datetime.now()},
                    "$inc": {"current_usage": pages_processed},
                },
            )

            if result.modified_count > 0:
                logger.debug(
                    "User usage updated",
                    extra={"user_id": user_id, "pages_processed": pages_processed},
                )
                return True

            return False

        except Exception as e:
            logger.error(f"Error updating user usage: {e}", extra={"user_id": user_id})
            return False

    async def reset_user_password(self, user_id: str, new_password: str) -> bool:
        """
        Reset user password with validation.

        Args:
            user_id: User ID
            new_password: New password

        Returns:
            True if reset successful, False otherwise
        """
        db = await self._get_db()

        try:
            # Password validation
            if len(new_password) < 8:
                raise UserValidationError("Password must be at least 8 characters")

            if new_password.isnumeric() or new_password.isalpha():
                raise UserValidationError("Password must contain letters and numbers")

            # Hash new password
            hashed_password = get_password_hash(new_password)

            result = await db.users.update_one(
                {"_id": ObjectId(user_id)},
                {
                    "$set": {
                        "hashed_password": hashed_password,
                        "updated_at": datetime.now(),
                        "login_attempts": 0,
                        "last_login_attempt": None,
                    }
                },
            )

            if result.modified_count > 0:
                logger.info(
                    "User password reset",
                    extra={"user_id": user_id, "action": "password_reset"},
                )
                return True

            return False

        except Exception as e:
            logger.error(
                f"Error resetting user password: {e}", extra={"user_id": user_id}
            )
            raise

    async def list_users(
        self,
        skip: int = 0,
        limit: int = 100,
        status: Optional[UserStatus] = None,
        role: Optional[UserRole] = None,
    ) -> List[UserResponse]:
        """
        List users with pagination and filtering.

        Args:
            skip: Number of records to skip
            limit: Maximum number of records to return
            status: Filter by user status
            role: Filter by user role

        Returns:
            List of UserResponse objects
        """
        db = await self._get_db()

        try:
            # Build query
            query = {}
            if status:
                query["status"] = status.value
            if role:
                query["role"] = role.value

            # Execute query with pagination
            cursor = db.users.find(query).skip(skip).limit(limit)
            users_docs = await cursor.to_list(length=limit)

            # Convert and return
            users = []
            for doc in users_docs:
                user_db = self._convert_mongo_doc_to_userdb(doc)
                if user_db:
                    users.append(UserResponse.from_user_db(user_db))

            logger.debug(
                f"Listed {len(users)} users",
                extra={
                    "skip": skip,
                    "limit": limit,
                    "filter_status": status.value if status else None,
                    "filter_role": role.value if role else None,
                },
            )

            return users

        except Exception as e:
            logger.error(f"Error listing users: {e}")
            return []


# FastAPI Dependency for UserService
def get_user_service() -> UserService:
    """Dependency injection for UserService"""
    return UserService()


async def get_current_user_service(
    user_service: UserService = Depends(get_user_service),
) -> UserService:
    """Get current UserService instance"""
    return user_service
