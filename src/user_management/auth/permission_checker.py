import logging
from typing import Any, List

from fastapi import Depends, HTTPException, status

from user_management.auth.auth import get_current_active_user
from user_management.models.permissions import Permission
from user_management.models.tokens import TokenData

logger = logging.getLogger("user_management.auth.permission_checker")


def _permission_value(p: Any) -> str:
    """Return a string permission name from either an Enum-like object with
    a .value attribute or a plain string. Keeps behavior stable when tests or
    environments supply plain strings instead of Permission enum members.
    """
    if hasattr(p, "value"):
        val = getattr(p, "value")
        if isinstance(val, str):
            return val
    if isinstance(p, str):
        return p
    return str(p)


class PermissionChecker:
    """Permission checker with comprehensive logging"""

    def __init__(self, required_permissions: List[Permission]):
        self.required_permissions = required_permissions
        self.permission_names = [perm.value for perm in required_permissions]

    def __call__(self, token_data: TokenData = Depends(get_current_active_user)):
        # token_data should be an active user's token payload

        user_id = getattr(token_data, "user_id", "unknown")
        user_email = getattr(token_data, "email", "unknown")

        # Normalize user permissions to string values for stable comparisons/logging
        user_permissions = [
            _permission_value(p) for p in getattr(token_data, "permissions", [])
        ]

        logger.info(
            f"Permission check initiated",
            extra={
                "user_id": user_id,
                "user_email": user_email,
                "required_permissions": self.permission_names,
                "user_permissions": user_permissions,
                "action": "permission_check",
            },
        )

        for perm in self.required_permissions:
            # compare by value string to be tolerant to different token shapes
            if perm.value not in user_permissions:
                logger.error(
                    f"Permission denied",
                    extra={
                        "user_id": user_id,
                        "user_email": user_email,
                        "missing_permission": perm.value,
                        "required_permissions": self.permission_names,
                        "user_permissions": user_permissions,
                        "action": "permission_denied",
                        "security_level": "high",
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"PERM_CHECKER: Permission {perm.value} is required",
                )

        logger.info(
            f"Permission check passed",
            extra={
                "user_id": user_id,
                "user_email": user_email,
                "required_permissions": self.permission_names,
                "action": "permission_granted",
            },
        )

        return token_data
