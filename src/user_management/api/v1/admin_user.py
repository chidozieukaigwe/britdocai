import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from user_management.admin.admin_user_service import AdminUserService
from user_management.auth.permission_checker import PermissionChecker
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB, UserRole, UserStatus

logger = logging.getLogger("user_management.api.v1.admin_user")

router = APIRouter()


# Admin-only endpoints
@router.get("/users", response_model=List[UserDB])
async def get_users(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    status: Optional[UserStatus] = None,
    role: Optional[UserRole] = None,
    admin_user: UserDB = Depends(PermissionChecker([Permission.USER_READ])),
):
    """Get users (admin only)"""
    try:
        users = await AdminUserService.get_users(
            skip=skip, limit=limit, status=status, role=role
        )
        logger.info(f"ADMIN_API: successfully fetched {len(users)} users ")
        return users
    except Exception as e:
        logger.error(f"ADMIN_API: Failed to get users: {e}")


@router.get("/users/{user_id}", response_model=UserDB)
async def get_user(
    user_id: str,
    admin_user: UserDB = Depends(PermissionChecker([Permission.USER_READ])),
):
    """Get user by ID (admin only)"""
    try:
        user = await AdminUserService.get_user(user_id=user_id)

        if not user:
            logger.error(f"ADMIN_API: Failed to get user: {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        logger.info(f"ADMIN_API: successfully fetched user: {user_id}")

        return user
    except Exception as e:
        logger.error(f"ADMIN_API: Failed to get user: {e}")


@router.patch("/users/{user_id}/status")
async def update_user_status(
    user_id: str,
    new_status: UserStatus,
    admin_user: UserDB = Depends(PermissionChecker([Permission.USER_MODIFY])),
):
    """Update user status (admin only"""
    try:
        success = await AdminUserService.update_user_status(
            user_id=user_id, status=new_status
        )

        if not success:
            logger.error(f"ADMIN_API: Failed to update user: {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        logger.info(f"ADMIN_API: successfully updated user: {user_id}")

        return {
            "message": f"User status updated to {new_status}",
        }

    except Exception as e:
        logger.error(f"ADMIN_API: Failed to update status: {e}")


@router.patch("/users/{user_id}/role")
async def update_user_role(
    user_id: str,
    new_role: UserRole,
    admin_user: UserDB = Depends(PermissionChecker([Permission.USER_MODIFY])),
):
    """Update user role (admin only)"""

    try:
        success = await AdminUserService.update_user_role(
            user_id=user_id, role=new_role
        )

        if not success:
            logger.error(f"ADMIN_API: Failed to update user role: {user_id}")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        logger.info(f"ADMIN_API: successfully updated user role: {user_id}")

        return {
            "message": f"User role updated to {new_role}",
        }

    except Exception as e:
        logger.error(f"ADMIN_API: Failed to update user: {e}")


@router.get("/stats/users")
async def get_user_stats(
    admin_user: UserDB = Depends(PermissionChecker([Permission.SYSTEM_STATS_READ])),
):
    """Get user statistics (admin only)"""
    try:
        stats = await AdminUserService.get_user_stats()
        logger.info(f"ADMIN_API: successfully fetched user stats: {stats}")
        return stats
    except Exception as e:
        logger.error(f"ADMIN_API: Failed to get user stats: {e}")
