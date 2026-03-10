import logging
import os
from datetime import datetime
from typing import Any, Coroutine, List, Optional

from ocr_engine.config.dependencies import get_database_service
from user_management.models.user_models import UserDB, UserRole, UserStatus

logger = logging.getLogger("user_management.admin_user_service")


class AdminUserService:
    @staticmethod
    async def get_users(
        skip: int = 0,
        limit: int = 100,
        status: Optional[UserStatus] = None,
        role: Optional[UserRole] = None,
    ) -> Optional[list[UserDB]]:
        """Get users with optional filtering"""
        try:
            db = get_database_service().database

            query = {}

            if status:
                query["status"] = status
            if role:
                query["role"] = role

            users = (
                await db.users.find(query).skip(skip).limit(limit).to_list(length=limit)
            )

            return [UserDB(**user) for user in users]
        except Exception as e:
            logger.error(f"ADMIN_USER_SERVICE: Failed to get users from database: {e}")

    @staticmethod
    async def get_user(user_id: str) -> Optional[UserDB]:
        """Get user by ID (admin version)"""
        try:
            db = get_database_service().database
            user = await db.users.find_one({"_id": user_id})
            return UserDB(**user) if user else None
        except Exception as e:
            logger.error(
                f"ADMIN_USER_SERVICE: Failed to get user by ID from database: {e}"
            )

    @staticmethod
    async def update_user_status(user_id: str, status: UserStatus) -> Optional[bool]:
        """Update user status."""
        try:
            db = get_database_service().database
            result = await db.users.update_one(
                {"_id": user_id},
                {
                    "$set": {
                        "status": status,
                        "updated_at": datetime.now(),
                    }
                },
            )
            return result.modified_count > 0
        except Exception as e:
            logger.error(
                f"ADMIN_USER_SERVICE: Failed to update user status from database: {e}"
            )

    @staticmethod
    async def update_user_role(user_id: str, role: UserRole) -> Optional[bool]:
        try:
            db = get_database_service().database
            result = await db.users.update_one(
                {"_id": user_id},
                {
                    "$set": {
                        "role": role,
                        "updated_at": datetime.now(),
                    }
                },
            )
        except Exception as e:
            logger.error(
                f"ADMIN_USER_SERVICE: Failed to update user role in database: {e}"
            )

    @staticmethod
    async def get_user_stats():
        """Get user statistics for admin dashboard"""
        try:
            db = get_database_service().database

            pipeline = [
                {
                    "$group": {
                        "_id": "$status",
                        "count": {"$sum": 1},
                    }
                }
            ]

            cursor = await db.users.aggregate(pipeline)
            status_stats = await cursor.to_list(length=None)

            pipeline_role = [
                {
                    "$group": {
                        "_id": "$role",
                        "count": {"$sum": 1},
                    }
                }
            ]

            cursor = await db.users.aggregate(pipeline_role)
            role_stats = await cursor.to_list(length=None)

            return {
                "by_status": {stat["_id"]: stat["count"] for stat in status_stats},
                "by_role": {stat["_id"]: stat["count"] for stat in role_stats},
            }
        except Exception as e:
            logger.error(
                f"ADMIN_USER_SERVICE: Failed to get user statistics from database: {e}"
            )
