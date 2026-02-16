from typing import List
import logging
from fastapi import Depends, HTTPException, status

from user_management.auth.auth import get_current_active_user
from user_management.models.permissions import Permission
from user_management.models.tokens import TokenData

logger = logging.getLogger("user_management.auth.permission_checker")

class PermissionChecker:
    """Permission checker with comprehensive logging"""

    def __init__(self, required_permissions: List[Permission]):
        self.required_permissions = required_permissions
        self.permission_names = [perm.value for perm in required_permissions]

    def __call__(self, token_data: TokenData = Depends(get_current_active_user)):
        # token_data should be an active user's token payload

        user_id = getattr(token_data, "user_id", 'unknown')
        user_email = getattr(token_data, "email", 'unknown')

        logger.info(f"Permission check initiated", extra={
            "user_id": user_id,
            "user_email": user_email,
            "required_permissions": self.permission_names,
            "user_permissions": [p.value for p in token_data.permissions],
            "action": "permission_check"
        })

        for perm in self.required_permissions:
            if perm not in token_data.permissions: # This now comes from the token
                logger.error(f"Permission denied", extra={
                    "user_id": user_id,
                    "user_email": user_email,
                    "missing_permission": perm.value,
                    "required_permissions": self.permission_names,
                    "user_permissions": [p.value for p in token_data.permissions],
                    "action": "permission_denied",
                    "security_level": "high"
                })
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"PERM_CHECKER: Permission {perm.value} is required"
                )

        logger.info(f"Permission check passed", extra={
            "user_id": user_id,
            "user_email": user_email,
            "required_permissions": self.permission_names,
            "action": "permission_granted"
        })

        return token_data
