from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from bson import ObjectId
from pydantic import BaseModel, Field

from user_management.models.user_models import PyObjectId


class UsageType(str, Enum):
    DOCUMENT_PROCESSING = "document_processing"
    PAGE_PROCESSING = "page_processing"
    API_CALL = "api_call"
    STORAGE = "storage"


class BillingCycle(str, Enum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"


class UsageRecord(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    client_id: Optional[str] = None  # For multi-tenant context
    usage_type: UsageType
    quantity: float  # Pages processed, API calls, storage MB, etc.
    unit_cost: float  # Cost per unit
    total_cost: float  # quantity * unit_cost
    resource_id: Optional[str] = None  # job_id, document_id, etc.
    metadata: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=datetime.now)
    billing_cycle: str  # "2024-01", "2024-Q1", etc.

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


class QuotaLimit(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    usage_type: UsageType
    limit_value: float  # Maximum allowed quantity
    current_usage: float = 0.0
    billing_cycle: str
    reset_date: datetime
    is_hard_limit: bool = True  # Hard limit blocks, soft limit warns

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}


class BillingInvoice(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    client_id: Optional[str] = None
    invoice_number: str
    billing_cycle: str
    period_start: datetime
    period_end: datetime
    total_amount: float
    currency: str = "GBP"
    status: str = "draft"  # draft, sent, paid, overdue
    usage_records: List[str] = Field(default_factory=list)  # List of usage record IDs
    created_at: datetime = Field(default_factory=datetime.now)
    due_date: datetime

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {ObjectId: str}
