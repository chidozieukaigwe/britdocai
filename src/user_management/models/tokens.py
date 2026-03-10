from datetime import datetime
from typing import List, Optional

from bson import ObjectId
from pydantic import BaseModel, EmailStr, Field, field_validator

from user_management.models.permissions import Permission
from user_management.models.user_models import PyObjectId


class EmailVerificationToken(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    email: EmailStr = Field(alias="email")
    token: str
    created: datetime = Field(default_factory=datetime.now)
    expires_at: datetime
    used_at: Optional[datetime] = None
    user_id: str

    class Config:
        validate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}

    @field_validator("expires_at")
    def validate_expiry(cls, v, values):
        """Ensure expiry is in the future"""
        if v <= datetime.now():
            raise ValueError("Expiry must be in the future")
        return v


class PasswordResetToken(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    email: EmailStr
    token: str
    created_at: datetime = Field(default_factory=datetime.now)
    expires_at: datetime
    used_at: Optional[datetime] = None
    user_id: str

    class Config:
        validate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    user_id: Optional[str] = None
    email: Optional[str] = None
    permissions: List[Permission] = []


class TokenBlacklist(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    jti: str  # JWT ID
    token: str  # The actual token string (optional, can be hashed for security)
    expires_at: datetime
    blacklisted_at: datetime = Field(default_factory=datetime.now)
    reason: Optional[str] = None  # e.g., "logout", "password_change"

    class Config:
        validate_by_name = True
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}
