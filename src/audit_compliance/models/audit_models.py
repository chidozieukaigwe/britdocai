from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional, Union

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from user_management.models.user_models import PyObjectId, UserRole


class AuditAction(str, Enum):
    USER_LOGIN = "user:login"
    USER_LOGOUT = "user:logout"
    USER_REGISTER = "user:register"
    USER_DELETE = "user:delete"
    # USER_UPDATE = "user:update"
    USER_VERIFY_EMAIL = "user:verify_email"
    USER_PASSWORD_RESET = "user:password_reset"
    DOCUMENT_UPLOAD = "document:upload"
    DOCUMENT_PROCESS = "document:process"
    DOCUMENT_DOWNLOAD = "document:download"
    DOCUMENT_DELETE = "document:delete"
    USER_ROLE_CHANGE = "user:role_change"
    USER_STATUS_CHANGE = "user:status_change"


class AuditLog(BaseModel):
    id: Union[PyObjectId, ObjectId, str] = Field(
        default_factory=PyObjectId, alias="_id"
    )
    user_id: Optional[str] = Field(None, max_length=100)
    user_email: Optional[EmailStr] = None
    user_role: Optional[UserRole] = None
    action: str
    resource_id: Optional[str] = None  # e.g document_id, user_id affected
    resource_type: Optional[str] = None  # e.g., "document", "user"
    ip_address: Optional[str] = None
    user_agent: Optional[str] = Field(None, max_length=1024)
    timestamp: datetime = Field(default_factory=datetime.now)
    details: Dict[str, Any] = Field(default_factory=dict)
    status: str = "success"  # or "failed"
    error_message: Optional[str] = None

    @field_validator("id", mode="before")
    @classmethod
    def validate_id(cls, v):
        """Convert ObjectId or string to PyObjectId"""
        if v is None:
            return PyObjectId()
        if isinstance(v, ObjectId):
            return PyObjectId.validate(str(v))
        if isinstance(v, str):
            return PyObjectId.validate(v)
        return v

    @field_validator("user_id", mode="before")
    @classmethod
    def validate_user_id(cls, v):
        """Coerce integers to string"""
        if isinstance(v, int):
            return str(v)
        return v

    @field_validator("action")
    @classmethod
    def validate_action_not_empty(cls, v):
        if not v or not v.strip():
            raise ValueError("Action cannot be empty")
        return v

    @field_validator("status")
    @classmethod
    def validate_status(cls, v):
        allowed = {"success", "failed", "pending"}
        if v not in allowed:
            raise ValueError(f"Status must be one of {allowed}")
        return v

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        populate_by_name=True,
        json_encoders={ObjectId: str},
    )
