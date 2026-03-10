import json
import os
from datetime import datetime
from typing import Dict, Optional

from bson import ObjectId
from pydantic import BaseModel, Field

from user_management.models.user_models import PyObjectId


class Subscription(BaseModel):
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")
    user_id: str
    tier: str = "free"  # free, starter, professional, business
    monthly_quota_documents: int = 100
    # API credits: number of API calls per billing cycle included in the tier
    monthly_api_credits: int = 100
    # Quick-access counters (kept for convenience; main source of truth is quota_limits)
    api_calls_used: int = 0
    # Price per API call when billed as overage (GBP only per current pricing)
    api_overage_unit_price: float = 0.01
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


# Centralized default tier->rate-limit mapping used by rate limiter and elsewhere.
DEFAULT_TIER_MAP: Dict[str, int] = {
    "free": 100,
    "starter": 1000,
    "professional": 5000,
    "business": 20000,
}


def load_tier_map_from_env() -> Dict[str, int]:
    """Load RATE_LIMIT_TIER_MAP from env (JSON) if present, otherwise return DEFAULT_TIER_MAP.

    The function is defensive: if parsing fails or the value is invalid, it returns the
    DEFAULT_TIER_MAP. This centralization prevents drift between places that use tier limits.
    """
    raw = os.getenv("RATE_LIMIT_TIER_MAP")
    if not raw:
        return DEFAULT_TIER_MAP.copy()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            # Normalize keys to strings and values to ints where possible
            out: Dict[str, int] = {}
            for k, v in parsed.items():
                try:
                    out[str(k)] = int(v)
                except Exception:
                    # Skip invalid entries
                    continue
            if out:
                return out
    except Exception:
        pass
    return DEFAULT_TIER_MAP.copy()
