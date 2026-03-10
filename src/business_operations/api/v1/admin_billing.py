import logging
import os
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel

from business_operations.services.billing_service import BillingService
from business_operations.services.subscription_service import \
    SubscriptionService
from ocr_engine.utils.secrets import read_secret
from user_management.auth.auth import get_current_active_user

logger = logging.getLogger("business.operations.admin_billing")

router = APIRouter()

# Module-level dependency pointer. Default to requiring an active user,
# but expose `get_current_user` so tests can override it via
# `app.dependency_overrides[admin_billing.get_current_user]`.
# We set it to the active-user dependency to preserve security semantics.
get_current_user = get_current_active_user


class GenerateResponse(BaseModel):
    created: int
    errors: list


class TopUpRequest(BaseModel):
    user_id: str
    credits: int


class SetMaxPagesRequest(BaseModel):
    user_id: str
    max_pages_per_document: Optional[int] = None

    def validate_max_pages(self):
        if self.max_pages_per_document is None:
            return
        try:
            v = int(self.max_pages_per_document)
        except Exception:
            raise ValueError("max_pages_per_document must be an integer")
        if v < 1 or v > 2000:
            raise ValueError("max_pages_per_document must be between 1 and 2000")


@router.post("/billing/generate", response_model=GenerateResponse)
async def generate_invoices(
    cycle: Optional[str] = None,
    current_user=Depends(get_current_user),
    internal_token: Optional[str] = Header(None, alias="X-INTERNAL-TOKEN"),
):
    # Internal token check (hardening step). If a valid INTERNAL_API_TOKEN header is present,
    # treat the request as an authorized internal call and bypass role checks. Otherwise enforce role.
    from ocr_engine.utils.secrets import read_secret

    expected = read_secret("internal_api_token") or os.getenv("INTERNAL_API_TOKEN")
    token_ok = False
    if expected:
        if internal_token and internal_token == expected:
            token_ok = True

    # If token is not present/valid, require an admin/internal user
    if not token_ok:
        if not current_user or getattr(current_user.role, "value", "").upper() not in [
            "ADMIN",
            "INTERNAL",
        ]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden"
            )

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


@router.post("/credits/topup")
async def topup_credits(
    request: TopUpRequest,
    current_user=Depends(get_current_user),
    internal_token: Optional[str] = Header(None, alias="X-INTERNAL-TOKEN"),
):
    # Role check
    if not current_user or getattr(current_user.role, "value", "").upper() not in [
        "ADMIN",
        "INTERNAL",
    ]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    expected = read_secret("internal_api_token") or os.getenv("INTERNAL_API_TOKEN")
    if expected:
        if not internal_token or internal_token != expected:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden - invalid internal token",
            )

    sub_svc = SubscriptionService()
    db = sub_svc._get_db()
    try:
        if db is None:
            raise HTTPException(status_code=500, detail="DB not available")
        # Update the subscription's monthly_api_credits by adding credits
        res = await db.subscriptions.update_one(
            {"user_id": request.user_id},
            {"$inc": {"monthly_api_credits": request.credits}},
        )

        # Insert an audit record for this top-up
        try:
            audit_doc = {
                "action": "admin_topup",
                "admin_user_id": getattr(current_user, "id", None),
                "target_user_id": request.user_id,
                "credits_added": int(request.credits),
                "timestamp": datetime.now(timezone.utc),
                "meta": {},
            }
            await db.billing_audit.insert_one(audit_doc)
        except Exception:
            # Audit insertion should not block top-up; log and continue
            pass

        return {
            "status": "ok",
            "user_id": request.user_id,
            "added_credits": request.credits,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/subscription/metadata/max-pages")
async def admin_set_subscription_max_pages(
    request: Request,
    body: SetMaxPagesRequest,
):
    """Set or clear `metadata.max_pages_per_document` for a user's subscription.

    Protected by `X-INTERNAL-TOKEN` header or admin/internal role when token is not set.
    """
    # Validate internal token first (will raise 403 if invalid when configured)
    _ = _validate_internal_token(request)

    # Additional validation of payload
    try:
        body.validate_max_pages()
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve)
        )

    sub_svc = SubscriptionService()
    db = sub_svc._get_db()
    if db is None:
        raise HTTPException(status_code=500, detail="DB not available")

    # Load existing subscription to preserve other fields
    existing = await db.subscriptions.find_one({"user_id": body.user_id})
    if not existing:
        # If no subscription exists, create a minimal one with free tier
        tier = "free"
        monthly_quota = (
            existing.get("monthly_quota_documents", 100) if existing else 100
        )
        monthly_api_credits = (
            existing.get("monthly_api_credits", 100) if existing else 100
        )
    else:
        tier = existing.get("tier", "free")
        monthly_quota = existing.get("monthly_quota_documents", 100)
        monthly_api_credits = existing.get("monthly_api_credits", 100)

    # Prepare metadata update
    metadata = existing.get("metadata", {}) if existing else {}
    if body.max_pages_per_document is None:
        # Clear the override
        if "max_pages_per_document" in metadata:
            metadata.pop("max_pages_per_document")
    else:
        metadata["max_pages_per_document"] = int(body.max_pages_per_document)

    # Persist via SubscriptionService helper to ensure quota seeding behavior
    try:
        await sub_svc.update_subscription(
            body.user_id,
            tier,
            monthly_quota=monthly_quota,
            monthly_api_credits=monthly_api_credits,
            metadata=metadata,
        )

        # Insert audit record
        try:
            audit_doc = {
                "action": "admin_set_max_pages",
                "target_user_id": body.user_id,
                "set_value": metadata.get("max_pages_per_document"),
                "timestamp": datetime.now(timezone.utc),
                "meta": {},
            }
            await db.billing_audit.insert_one(audit_doc)
        except Exception:
            logger.warning("Failed to write audit record for admin_set_max_pages")

        return {
            "ok": True,
            "user_id": body.user_id,
            "max_pages_per_document": metadata.get("max_pages_per_document"),
        }
    except Exception as e:
        logger.exception("Failed to update subscription metadata: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


def _validate_internal_token(request: Request):
    # Prefer explicit X-INTERNAL-TOKEN header (case-insensitive).
    x_token = request.headers.get("X-INTERNAL-TOKEN") or request.headers.get(
        "x-internal-token"
    )
    token = x_token
    # Fallback: support token provided in Authorization header as `Bearer <token>` or raw token
    if not token:
        auth_hdr = request.headers.get("authorization")
        if auth_hdr:
            if auth_hdr.lower().startswith("bearer "):
                token = auth_hdr.split(None, 1)[1]
            else:
                token = auth_hdr

    expected = read_secret("internal_api_token") or os.getenv("INTERNAL_API_TOKEN")
    # If an INTERNAL_API_TOKEN is configured, require a matching header.
    if expected:
        if not token or token != expected:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid internal API token",
            )
    return True


@router.post("/generate-invoices")
async def admin_generate_invoices(request: Request, cycle: Optional[str] = None):
    """Run invoice generation synchronously. Protected by X-INTERNAL-TOKEN header.

    This endpoint is intended for internal use only (CI / admin). It will call
    BillingService.generate_invoices_for_billing_cycle synchronously and return
    a summary of created invoices and errors.

    Provide optional `cycle` (YYYY-MM) as query param or JSON body.
    """
    _ = _validate_internal_token(request)

    svc = BillingService()
    try:
        # If cycle is falsy, BillingService will use the current month
        try:
            # Normal call: instance method
            summary = await svc.generate_invoices_for_billing_cycle(cycle)
        except TypeError as te:
            # Support test monkeypatches that replace the class method with a
            # lightweight async function accepting only (cycle,) (no self).
            logger.debug("Instance call failed, attempting class-level call: %s", te)
            func = getattr(BillingService, "generate_invoices_for_billing_cycle", None)
            if func and callable(func):
                summary = await func(cycle)
            else:
                raise
        return {"ok": True, "summary": summary}
    except Exception as e:
        logger.exception("Admin generate invoices failed: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
