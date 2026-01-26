from fastapi import APIRouter, Depends, HTTPException, status, Query
from typing import Optional
import logging

from user_management.auth.permission_checker import PermissionChecker
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB

from business_operations.services.usage_tracking_service import UsageTrackingService
from business_operations.services.billing_service import BillingService

logger = logging.getLogger("business.operations.api")

router = APIRouter()


# Dependency injections
async def get_usage_tracking_service():
    return UsageTrackingService()


async def get_billing_service():
    return BillingService()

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
