from fastapi import APIRouter, Depends, HTTPException, status, Query
from typing import Optional
import logging

from user_management.auth.permission_checker import PermissionChecker
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB

from business_operations.services.usage_tracking_service import UsageTrackingService
from business_operations.services.billing_service import BillingService
from business_operations.services.subscription_service import SubscriptionService

TIER_DEFAULTS = {
    "free": {"monthly_quota_documents": 100, "price": 0.0},
    "starter": {"monthly_quota_documents": 500, "price": 29.99},
    "professional": {"monthly_quota_documents": 2000, "price": 99.0},
    "business": {"monthly_quota_documents": 10000, "price": 299.0}
}

logger = logging.getLogger("business.operations.api")

router = APIRouter()


# Dependency injections
async def get_usage_tracking_service():
    return UsageTrackingService()


async def get_billing_service():
    return BillingService()


async def get_subscription_service():
    return SubscriptionService()


@router.get("/usage/my-usage")
async def get_my_usage(
        billing_cycle: Optional[str] = Query(None, description="Billing cycle in YYYY-MM format"),
        current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
        usage_service: UsageTrackingService = Depends(get_usage_tracking_service),
):
    """Get current user's usage summary"""
    try:
        usage_summary = await usage_service.get_user_usage_summary(str(current_user.id), billing_cycle)

        return {
            "user_id": str(current_user.id),
            "billing_cycle": usage_summary.get("billing_cycle"),
            "usage": usage_summary.get("usage_by_type", {}),
            "totals": usage_summary.get("totals", {})
        }

    except Exception as e:
        logger.error(f"Failed to get user usage: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve usage data"
        )


@router.get("/billing/my-invoices")
async def get_my_invoices(
        limit: int = Query(10, ge=1, le=50),
        current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
        billing_service: BillingService = Depends(get_billing_service),
):
    """Get current user's invoices"""
    try:
        invoices = await billing_service.get_user_invoices(str(current_user.id), limit)

        return {
            "invoices": [invoice.model_dump() for invoice in invoices]
        }

    except Exception as e:
        logger.error(f"Failed to get user invoices: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve invoices"
        )


@router.post("/subscribe")
async def subscribe(
        tier: str,
        current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
        subscription_service: SubscriptionService = Depends(get_subscription_service)
):
    """Create or update a user's subscription (minimal implementation)."""
    tier = tier.lower()
    if tier not in TIER_DEFAULTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tier")

    defaults = TIER_DEFAULTS[tier]
    # Create subscription record
    sub = await subscription_service.get_subscription(str(current_user.id))
    if sub:
        # Update existing
        await subscription_service.db.subscriptions.update_one({"user_id": str(current_user.id)}, {"$set": {"tier": tier, "monthly_quota_documents": defaults["monthly_quota_documents"]}})
    else:
        await subscription_service.create_subscription(str(current_user.id), tier, monthly_quota=defaults["monthly_quota_documents"])

    return {"status": "ok", "tier": tier, "monthly_quota": defaults["monthly_quota_documents"]}
