from fastapi import APIRouter, Depends, HTTPException, status, Header
from pydantic import BaseModel
from typing import Optional
import os
from business_operations.services.billing_service import BillingService
from user_management.auth.auth import get_current_user
from business_operations.services.subscription_service import SubscriptionService
from datetime import datetime

router = APIRouter()

class GenerateResponse(BaseModel):
    created: int
    errors: list

class TopUpRequest(BaseModel):
    user_id: str
    credits: int

@router.post("/internal/billing/generate", response_model=GenerateResponse)
async def generate_invoices(
    cycle: Optional[str] = None,
    current_user = Depends(get_current_user),
    internal_token: Optional[str] = Header(None, alias="X-INTERNAL-TOKEN")
):
    # Role check remains
    if not current_user or getattr(current_user.role, 'value', '').upper() not in ['ADMIN', 'INTERNAL']:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    # Internal token check (hardening step)
    expected = os.getenv("INTERNAL_API_TOKEN")
    if expected:
        # If INTERNAL_API_TOKEN is set, require header to match
        if not internal_token or internal_token != expected:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden - invalid internal token")

    if cycle is None:
        # Default to current month
        from datetime import datetime
        cycle = datetime.now().strftime("%Y-%m")

    svc = BillingService()
    try:
        summary = await svc.generate_invoices_for_billing_cycle(cycle)
        return GenerateResponse(**summary)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/internal/credits/topup")
async def topup_credits(
    request: TopUpRequest,
    current_user = Depends(get_current_user),
    internal_token: Optional[str] = Header(None, alias="X-INTERNAL-TOKEN")
):
    # Role check
    if not current_user or getattr(current_user.role, 'value', '').upper() not in ['ADMIN', 'INTERNAL']:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    expected = os.getenv("INTERNAL_API_TOKEN")
    if expected:
        if not internal_token or internal_token != expected:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden - invalid internal token")

    sub_svc = SubscriptionService()
    db = sub_svc._get_db()
    try:
        if db is None:
            raise HTTPException(status_code=500, detail="DB not available")
        # Update the subscription's monthly_api_credits by adding credits
        res = await db.subscriptions.update_one({"user_id": request.user_id}, {"$inc": {"monthly_api_credits": request.credits}})

        # Insert an audit record for this top-up
        try:
            audit_doc = {
                "action": "admin_topup",
                "admin_user_id": getattr(current_user, 'id', None),
                "target_user_id": request.user_id,
                "credits_added": int(request.credits),
                "timestamp": datetime.utcnow(),
                "meta": {}
            }
            await db.billing_audit.insert_one(audit_doc)
        except Exception:
            # Audit insertion should not block top-up; log and continue
            pass

        return {"status": "ok", "user_id": request.user_id, "added_credits": request.credits}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
