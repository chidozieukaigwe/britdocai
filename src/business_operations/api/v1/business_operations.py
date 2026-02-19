from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status, Query, Request, Header
from typing import Optional
import logging
import json
import os

from user_management.auth.permission_checker import PermissionChecker
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB

from business_operations.services.usage_tracking_service import UsageTrackingService
from business_operations.services.billing_service import BillingService
from business_operations.services.subscription_service import SubscriptionService
from business_operations.services.notification_service import NotificationService

TIER_DEFAULTS = {
    "free": {"monthly_quota_documents": 100, "monthly_api_credits": 100, "price": 0.0},
    "starter": {"monthly_quota_documents": 500, "monthly_api_credits": 1000, "price": 29.99},
    "professional": {"monthly_quota_documents": 2000, "monthly_api_credits": 5000, "price": 99.0},
    "business": {"monthly_quota_documents": 10000, "monthly_api_credits": 20000, "price": 299.0}
}

logger = logging.getLogger("business.operations.api")

router = APIRouter()

# Namespace internal/admin endpoints under /internal to keep them separated from public API.
# Try to include the admin router; if the module cannot be imported at import-time (in some test/startup scenarios),
# register lightweight proxy endpoints that will lazily import and delegate to the real admin handlers at runtime.
try:
    from business_operations.api.v1 import admin_billing as _admin_billing
    # mount admin router under /internal so endpoints become /api/v1/business/internal/...
    router.include_router(_admin_billing.router, prefix="/internal", tags=["business_operations_admin"])
except Exception as _import_exc:
    logger.warning(f"Admin billing router not importable at module import-time: {_import_exc}. Registering lazy proxy endpoints.")
    # Lazy proxy: delegate to admin_billing handlers when called
    # Use active-user dependency for admin/internal operations to ensure only active accounts can call these
    from user_management.auth.auth import get_current_active_user as _get_current_user

    async def _lazy_call_admin_generate(cycle: Optional[str] = None, current_user = Depends(_get_current_user), internal_token: Optional[str] = Header(None, alias="X-INTERNAL-TOKEN")):
        try:
            import importlib
            admin = importlib.import_module('business_operations.api.v1.admin_billing')
            # Delegate to admin.generate_invoices
            return await admin.generate_invoices(cycle=cycle, current_user=current_user, internal_token=internal_token)
        except Exception as e:
            logger.exception(f"Failed to delegate to admin.generate_invoices: {e}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    async def _lazy_call_admin_topup(request, current_user = Depends(_get_current_user), internal_token: Optional[str] = Header(None, alias="X-INTERNAL-TOKEN")):
        try:
            import importlib
            admin = importlib.import_module('business_operations.api.v1.admin_billing')
            # Build Pydantic model for request if available
            TopUpRequest = getattr(admin, 'TopUpRequest', None)
            if TopUpRequest:
                req_model = TopUpRequest(**(request.dict() if hasattr(request, 'dict') else dict(request)))
                return await admin.topup_credits(request=req_model, current_user=current_user, internal_token=internal_token)
            # Fallback: call with raw request
            return await admin.topup_credits(request=request, current_user=current_user, internal_token=internal_token)
        except Exception as e:
            logger.exception(f"Failed to delegate to admin.topup_credits: {e}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    # Register proxy endpoints under the internal prefix
    router.post('/internal/billing/generate', response_model=None)(_lazy_call_admin_generate)
    router.post('/internal/credits/topup')(_lazy_call_admin_topup)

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
    # Create or update subscription record using service helper that also seeds quota_limits
    api_credits = defaults.get("monthly_api_credits", 100)
    await subscription_service.update_subscription(str(current_user.id), tier, monthly_quota=defaults["monthly_quota_documents"], monthly_api_credits=api_credits)

    return {"status": "ok", "tier": tier, "monthly_quota": defaults["monthly_quota_documents"]}


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request):
    """Receive Stripe webhook events and update invoices/subscriptions accordingly.

    This endpoint verifies Stripe signatures when STRIPE_WEBHOOK_SECRET is set and the
    Stripe SDK is available; otherwise it falls back to permissive JSON parsing (useful
    in tests). In production, set STRIPE_WEBHOOK_SECRET and ensure Stripe sends the
    signature header.
    """
    payload = None
    stripe_sig = getattr(request, "headers", {}).get("Stripe-Signature") if hasattr(request, "headers") else None
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET")

    if webhook_secret and stripe_sig:
        try:
            raw_body = await request.body()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid webhook payload")

        try:
            import stripe
        except Exception:
            logger.warning("Stripe webhook secret set but stripe SDK not available")
            raise HTTPException(status_code=400, detail="stripe-sdk-not-available")

        try:
            stripe.Webhook.construct_event(raw_body, stripe_sig, webhook_secret)
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="invalid webhook signature")

    if payload is None:
        try:
            payload = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON payload")

    event_type = payload.get('type')
    data_obj = payload.get('data', {}).get('object', {})

    # Defensive DB access
    try:
        from ocr_engine.config.dependencies import get_database_service
        db = get_database_service().database
    except Exception:
        db = None

    try:
        if event_type == 'invoice.payment_succeeded':
            # Try to find invoice by invoice_number in metadata, then by user_id + billing_cycle
            metadata = data_obj.get('metadata', {}) or {}
            invoice_number = metadata.get('invoice_number') or data_obj.get('number')
            user_id = metadata.get('user_id')
            tx_id = data_obj.get('id') or data_obj.get('payment_intent')

            if db is not None:
                invoice = None
                if invoice_number:
                    invoice = await db.billing_invoices.find_one({'invoice_number': invoice_number})
                if not invoice and user_id:
                    invoice = await db.billing_invoices.find_one({'user_id': user_id, 'billing_cycle': metadata.get('billing_cycle')})
                if not invoice and user_id:
                    # fallback: most recent draft/due invoice for user
                    invoice = await db.billing_invoices.find_one({'user_id': user_id, 'status': {'$in': ['due', 'draft']}}, sort=[('created_at', -1)])

                if invoice:
                    attempt = {'timestamp': datetime.now(), 'success': True, 'transaction_id': tx_id, 'error': None}
                    await db.billing_invoices.update_one({'_id': invoice['_id']}, {'$push': {'payment_attempts': attempt}, '$set': {'status': 'paid'}})
                    # If the invoice is paid, clear pending overage if present
                    try:
                        await db.subscriptions.update_one({'user_id': invoice.get('user_id')}, {'$set': {'pending_overage_amount': 0, 'pending_overage_units': 0}})
                    except Exception:
                        logger.debug("No subscription to clear pending overage for")

        elif event_type == 'invoice.payment_failed':
            metadata = data_obj.get('metadata', {}) or {}
            invoice_number = metadata.get('invoice_number') or data_obj.get('number')
            user_id = metadata.get('user_id')
            tx_id = data_obj.get('id') or data_obj.get('payment_intent')

            if db is not None:
                invoice = None
                if invoice_number:
                    invoice = await db.billing_invoices.find_one({'invoice_number': invoice_number})
                if not invoice and user_id:
                    invoice = await db.billing_invoices.find_one({'user_id': user_id, 'billing_cycle': metadata.get('billing_cycle')})
                if invoice:
                    attempt_number = len(invoice.get('payment_attempts', []) or []) + 1
                    attempt = {'timestamp': datetime.now(), 'success': False, 'transaction_id': tx_id, 'error': 'payment_failed', 'attempt_number': attempt_number}
                    await db.billing_invoices.update_one({'_id': invoice['_id']}, {'$push': {'payment_attempts': attempt}, '$set': {'status': 'due'}})
                    # Notify dunning path (fire-and-forget best-effort)
                    try:
                        notif = NotificationService()
                        await notif.notify_payment_failed(invoice.get('user_id'), invoice.get('invoice_number'), attempt_number, float(invoice.get('total_amount', 0)), attempt.get('error'))
                    except Exception:
                        logger.warning("Failed to send payment failure notification from webhook")

        elif event_type == 'customer.subscription.updated' or event_type == 'subscription.updated':
            # Update subscription record fields
            metadata = data_obj.get('metadata', {}) or {}
            user_id = metadata.get('user_id') or data_obj.get('customer')
            status = data_obj.get('status')
            plan = None
            if 'items' in data_obj and isinstance(data_obj['items'], dict):
                # stripe structure may vary; try to extract plan id
                try:
                    plan = data_obj['items']['data'][0]['price']['id']
                except Exception:
                    plan = None

            if db is not None and user_id:
                update = {}
                if status:
                    update['payment_status'] = status
                if plan:
                    update['plan'] = plan
                if update:
                    await db.subscriptions.update_one({'user_id': user_id}, {'$set': update}, upsert=False)

        # Accept everything to avoid retries; in prod verify signatures and respond 2xx only on valid events
        return {'status': 'ok'}

    except Exception as e:
        logger.exception(f"Failed to process Stripe webhook: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/usage/api-credits")
async def get_api_credits(
    current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
    subscription_service: SubscriptionService = Depends(get_subscription_service)
):
    """Return API credits summary for the current user."""
    try:
        summary = await subscription_service.get_api_credits(str(current_user.id))
        return summary
    except Exception as e:
        logger.error(f"Failed to get API credits for user {current_user.id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to retrieve API credits")
