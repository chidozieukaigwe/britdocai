from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Optional
from business_operations.services.billing_service import BillingService
from user_management.auth.auth import get_current_user

router = APIRouter()

class GenerateResponse(BaseModel):
    created: int
    errors: list

@router.post("/internal/billing/generate", response_model=GenerateResponse)
async def generate_invoices(cycle: Optional[str] = None, current_user = Depends(get_current_user)):
    # This endpoint is internal: enforce that current_user is admin/internal
    if not current_user or getattr(current_user.role, 'value', '').upper() not in ['ADMIN', 'INTERNAL']:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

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

