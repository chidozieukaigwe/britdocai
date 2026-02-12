from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from bson import ObjectId
from user_management.models.user_models import PyObjectId


class Subscription(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    tier: str = "free"  # free, starter, professional, business
    monthly_quota_documents: int = 100
    stripe_customer_id: Optional[str] = None
    stripe_subscription_id: Optional[str] = None
    pending_overage_amount: float = 0.0
    pending_overage_units: float = 0.0
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


class OverageRecord(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    billing_cycle: str
    usage_type: str
    units: float
    amount: float
    created_at: datetime = Field(default_factory=datetime.now)

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}

