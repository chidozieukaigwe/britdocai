# ...existing code...
from datetime import datetime
from typing import List, Optional, Dict, Any

from pydantic import BaseModel, Field


class InvoiceItem(BaseModel):
    description: str
    units: float
    unit_price: float
    amount: float


class BillingInvoice(BaseModel):
    id: Optional[str] = Field(None, alias="_id")
    invoice_id: str
    user_id: str
    billing_cycle: str  # YYYY-MM
    items: List[InvoiceItem]
    base_tier_price: float = 0.0
    overage_amount: float = 0.0
    total_amount: float
    status: str = "draft"  # draft|issued|paid|failed|cancelled
    created_at: datetime = Field(default_factory=datetime.utcnow)
    due_date: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    metadata: Dict[str, Any] = {}

