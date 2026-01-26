from datetime import datetime
from typing import Optional, Dict, Any

from bson import ObjectId
from pydantic import BaseModel, Field
from enum import Enum

from user_management.models.user_models import PyObjectId, UserRole

class AuditAction(str, Enum):
    USER_LOGIN = "user:login"
    USER_LOGOUT = "user:logout"
    USER_REGISTER = "user:register"
    USER_VERIFY_EMAIL = "user:verify_email"
    USER_PASSWORD_RESET = "user:password_reset"
    DOCUMENT_UPLOAD = "document:upload"
    DOCUMENT_PROCESS = "document:process"
    DOCUMENT_DOWNLOAD = "document:download"
    DOCUMENT_DELETE = "document:delete"
    USER_ROLE_CHANGE = "user:role_change"
    USER_STATUS_CHANGE = "user:status_change"

class AuditLog(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: Optional[str] = None
    user_email: Optional[str] = None
    user_role: Optional[UserRole] = None
    action: str
    resource_id: Optional[str] = None # e.g document_id, user_id affected
    resource_type: Optional[str] = None # e.g., "document", "user"
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.now)
    details: Dict[str, Any] = Field(default_factory=dict)
    status: str = "success" # or "failed"
    error_message: Optional[str] = None

    class Config:
        arbitrary_types_allowed = True
        validate_by_name = True
        json_encoders = {ObjectId: str}