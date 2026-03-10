from enum import Enum


# --- Permission and Role Definitions ---
# Define Granular permissions
class Permission(str, Enum):
    # Document Permissions
    DOCUMENT_UPLOAD = "document:upload"
    DOCUMENT_PROCESS = "document:process"
    DOCUMENT_READ_OWN = "document:read:own"
    DOCUMENT_READ_ALL = "document:read:all"
    DOCUMENT_DELETE_OWN = "document:delete:own"
    DOCUMENT_DELETE_ALL = "document:delete:all"

    # User Management Permissions (Admins/Internals)
    USER_READ = "user:read"
    USER_MODIFY = "user:modify"

    # System Permissions
    SYSTEM_STATS_READ = "system:stats:read"


# Define roles as collections of permissions
ROLE_PERMISSIONS = {
    "admin": [
        Permission.DOCUMENT_UPLOAD,
        Permission.DOCUMENT_PROCESS,
        Permission.DOCUMENT_READ_ALL,
        Permission.DOCUMENT_DELETE_ALL,
        Permission.USER_READ,
        Permission.USER_MODIFY,
        Permission.SYSTEM_STATS_READ,
    ],
    "internal": [
        Permission.DOCUMENT_UPLOAD,
        Permission.DOCUMENT_PROCESS,
        Permission.DOCUMENT_READ_ALL,  # Internal users can see all client docs
        Permission.DOCUMENT_DELETE_OWN,
        Permission.SYSTEM_STATS_READ,
    ],
    "end_user": [
        Permission.DOCUMENT_UPLOAD,
        Permission.DOCUMENT_PROCESS,
        Permission.DOCUMENT_READ_OWN,
        Permission.DOCUMENT_DELETE_OWN,
    ],
}
