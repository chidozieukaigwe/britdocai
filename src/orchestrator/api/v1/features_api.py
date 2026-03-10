from typing import Any, Dict

from fastapi import APIRouter

from business_operations.services import feature_policy

router = APIRouter()


@router.get("/features")
async def get_features() -> Dict[str, Any]:
    """Return the feature flags and limits for all supported tiers."""
    tiers = ["free", "starter", "professional", "business"]
    result: Dict[str, Any] = {}
    for t in tiers:
        flags = feature_policy.flags_for_tier(t)
        max_pages = feature_policy.max_pages_for_tier(t)
        result[t] = {"flags": flags, "max_pages_per_document": max_pages}
    return {"tiers": result, "default_tier": "free"}
