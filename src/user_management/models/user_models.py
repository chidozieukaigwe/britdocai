from datetime import datetime
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, EmailStr, Field, field_validator, ConfigDict
from pydantic_core import core_schema
from enum import Enum
from bson import ObjectId

from user_management.models.permissions import Permission, ROLE_PERMISSIONS

# PyObjectID for handling MongoDB ObjectIds in Pydantic models
class PyObjectId(ObjectId):
    @classmethod
    def __get_pydantic_core_schema__(cls, source_type, handler):
        return core_schema.no_info_after_validator_function(
            cls.validate,
            core_schema.str_schema(),
            serialization=core_schema.to_string_ser_schema()
        )

    @classmethod
    def validate(cls, v):
        if isinstance(v, ObjectId):
            return str(v)
        if isinstance(v, str):
            try:
                ObjectId(v)
                return v
            except Exception:
                raise ValueError("Invalid ObjectId")
        raise TypeError("ObjectId or string required")

class UserRole(str, Enum):
    ADMIN = 'admin'
    INTERNAL = 'internal'
    END_USER = 'end_user'

class UserStatus(str, Enum):
    ACTIVE = 'active'
    PENDING = 'pending' # waiting for email verification
    SUSPENDED = 'suspended'
    DELETED = 'deleted'

class UserBase(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=1)
    company: Optional[str] = None
    role: UserRole = Field(...) # Single primary role

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        json_encoders = {ObjectId: str}
    )

class UserCreate(UserBase):
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")
    role: UserRole = Field(..., description="User role is required")

    @classmethod
    @field_validator("password")
    def password_complexity(cls, v):
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        if v.isnumeric():
            raise ValueError("Password must contain letters and numbers")
        if v.isalpha():
            raise ValueError("Password must contain letters and numbers")
        return v
        #  Add more complexity rules as needed (e.g., uppercase, numbers)


# Add this to user_models.py after UserCreate class

class UserUpdate(BaseModel):
    """Model for updating user information (partial updates allowed)"""

    email: Optional[EmailStr] = Field(
        None,
        description="User email address (must be unique)"
    )

    full_name: Optional[str] = Field(
        None,
        min_length=1,
        max_length=255,
        description="Full name of the user"
    )

    company: Optional[str] = Field(
        None,
        max_length=255,
        description="Company name"
    )

    current_password: Optional[str] = Field(
        None,
        min_length=8,
        description="Current password required for sensitive updates (email, password)"
    )

    new_password: Optional[str] = Field(
        None,
        min_length=8,
        description="New password. Must be provided with current_password."
    )

    model_config = ConfigDict(
        extra="forbid",  # Prevent extra fields from being accepted
        json_schema_extra={
            "example": {
                "full_name": "Updated Name",
                "company": "Updated Company Inc.",
                "current_password": "oldPassword123",
                "new_password": "newPassword456"
            }
        }
    )

    @field_validator("new_password")
    def validate_new_password(cls, v, info):
        """Validate new password complexity when provided"""
        if v is None:
            return v

        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")

        if v.isnumeric():
            raise ValueError("Password must contain letters and numbers")

        if v.isalpha():
            raise ValueError("Password must contain letters and numbers")

        # Check if current_password is provided when new_password is provided
        data = info.data
        if v and not data.get("current_password"):
            raise ValueError("Current password is required when setting a new password")

        return v

    @field_validator("email")
    def validate_email_change(cls, v, info):
        """Validate email changes require current password"""
        data = info.data
        if v and not data.get("current_password"):
            raise ValueError("Current password is required when changing email")
        return v

    def get_update_dict(self, exclude_unset: bool = True) -> Dict[str, Any]:
        """
        Convert update model to dictionary suitable for MongoDB update.
        Excludes None values and fields that shouldn't be directly updated.
        """
        # Start with all fields
        update_dict = self.model_dump(exclude_unset=exclude_unset)

        # Remove special fields that need separate handling
        update_dict.pop("current_password", None)
        update_dict.pop("new_password", None)

        # Remove None values
        update_dict = {k: v for k, v in update_dict.items() if v is not None}

        return update_dict

class UserDB(UserBase):
    id: Optional[str] = Field(default=None, alias="_id")
    hashed_password: str
    status: UserStatus = UserStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    email_verified: bool = False
    last_login: Optional[datetime] = None
    last_login_attempt: Optional[datetime] = None # Track last failed attempt
    login_attempts: int = 0
    quota_limit: int = 100 # Default OCR pages per month
    current_usage: int = 0

    model_config =  ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed = True,
        json_encoders = {ObjectId: str}
    )

    # Computed property for permissions based on role
    @property
    def permissions(self) -> List[Permission]:
        return ROLE_PERMISSIONS.get(self.role, [])

class UserResponse(BaseModel):
    id: Optional[str] = Field(default=None, alias="id")
    email: EmailStr
    full_name: str
    company: Optional[str] = None
    role: UserRole
    status: UserStatus
    created_at: datetime
    updated_at: datetime
    email_verified: bool
    last_login: Optional[datetime] = None
    quota_limit: int
    current_usage: int
    permissions: List[str] = Field(default_factory=list)  # Add permissions field

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed = True,
        json_encoders = {ObjectId: str}
    )

    @classmethod
    def from_user_db(cls, user_db: UserDB) -> 'UserResponse':
        """create UserResponse from UserDB, excluding sensitive fields"""

        permissions_list = [perm.value for perm in user_db.permissions]

        return cls(
            id=user_db.id,
            email=user_db.email,
            full_name=user_db.full_name,
            company=user_db.company,
            role=user_db.role,
            status=user_db.status,
            created_at=user_db.created_at,
            updated_at=user_db.updated_at,
            email_verified=user_db.email_verified,
            last_login=user_db.last_login,
            quota_limit=user_db.quota_limit,
            current_usage=user_db.current_usage,
            permissions=permissions_list  # Include permissions as strings
        )


class UserRegistrationResponse(BaseModel):
    message: str
    user_id: str
    user: Dict[str, Any]

    model_config = ConfigDict(
        populate_by_name=True,
        arbitrary_types_allowed = True,
        json_encoders = {ObjectId: str}
    )

    @classmethod
    def from_user_db(cls, user_db: UserDB) -> 'UserRegistrationResponse':
        """Create UserRegistrationResponse from UserDB"""
        user_dict = {
            "id": user_db.id,
            "email": user_db.email,
            "full_name": user_db.full_name,
            "company": user_db.company,
            "role": user_db.role,
            "status": user_db.status,
            "created_at": user_db.created_at,
            "updated_at": user_db.updated_at,
            "email_verified": user_db.email_verified,
            "last_login": user_db.last_login,
            "quota_limit": user_db.quota_limit,
            "current_usage": user_db.current_usage,
        }

        return cls(
            message="Registration successful. Please check your email for verification instructions",
            user_id=str(user_db.id),
            user=user_dict,
        )