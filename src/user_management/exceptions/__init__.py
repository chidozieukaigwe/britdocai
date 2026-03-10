# user_management/exceptions/__init__.py
"""
User management exceptions module.
"""

from .permission_denied_error import PermissionDeniedError
from .user_already_exists_error import UserAlreadyExistsError
from .user_not_found_error import UserNotFoundError
from .user_validation_error import UserValidationError

__all__ = [
    "UserAlreadyExistsError",
    "UserValidationError",
    "UserNotFoundError",
    "PermissionDeniedError",
]
