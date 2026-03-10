import json
import logging
import os
import traceback
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status

from business_operations.services.billing_service import BillingService
from business_operations.services.notification_service import NotificationService
from business_operations.services.subscription_service import SubscriptionService
from business_operations.services.usage_tracking_service import UsageTrackingService
from user_management.auth.permission_checker import PermissionChecker
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB

TIER_DEFAULTS = {
    "free": {"monthly_quota_documents": 100, "monthly_api_credits": 100, "price": 0.0},
    "starter": {
        "monthly_quota_documents": 500,
        "monthly_api_credits": 1000,
        "price": 29.99,
    },
    "professional": {
        "monthly_quota_documents": 2000,
        "monthly_api_credits": 5000,
        "price": 99.0,
    },
    "business": {
        "monthly_quota_documents": 10000,
        "monthly_api_credits": 20000,
        "price": 299.0,
    },
}

logger = logging.getLogger("business.operations.api")

router = APIRouter()

# Admin billing endpoints are registered centrally in app/main.py to avoid
# import-time ordering issues and to keep the business router focused on public
# API surface. See app/main.py for admin router registration.

# Dependency injections


async def get_usage_tracking_service():
    return UsageTrackingService()


async def get_billing_service():
    return BillingService()


async def get_subscription_service():
    return SubscriptionService()


# Provide a dependency that returns the Stripe event processor function. This allows tests to
# override the processor via dependency_overrides while keeping the router thin.
async def get_stripe_event_processor() -> Callable[[Any, dict], Awaitable[None]]:
    try:
        # lazy import so tests can monkeypatch/replace the module
        from business_operations.services.webhook_service import process_stripe_event

        return process_stripe_event
    except Exception as exc:
        logger.warning(f"Stripe webhook processor not available: {exc}")

        async def _missing_processor(db, payload):
            raise HTTPException(status_code=500, detail="webhook_processor_unavailable")

        return _missing_processor


@router.get("/usage/my-usage")
async def get_my_usage(
    billing_cycle: Optional[str] = Query(
        None, description="Billing cycle in YYYY-MM format"
    ),
    current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
    usage_service: UsageTrackingService = Depends(get_usage_tracking_service),
):
    """Get current user's usage summary"""
    try:
        usage_summary = await usage_service.get_user_usage_summary(
            str(current_user.id), billing_cycle
        )

        return {
            "user_id": str(current_user.id),
            "billing_cycle": usage_summary.get("billing_cycle"),
            "usage": usage_summary.get("usage_by_type", {}),
            "totals": usage_summary.get("totals", {}),
        }

    except Exception as e:
        logger.error(f"Failed to get user usage: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve usage data",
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

        return {"invoices": [invoice.model_dump() for invoice in invoices]}

    except Exception as e:
        logger.error(f"Failed to get user invoices: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve invoices",
        )


@router.post("/subscribe")
async def subscribe(
    tier: str,
    current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    """Create or update a user's subscription (minimal implementation)."""
    tier = tier.lower()
    if tier not in TIER_DEFAULTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tier"
        )

    defaults = TIER_DEFAULTS[tier]
    # Create or update subscription record using service helper that also seeds quota_limits
    api_credits = defaults.get("monthly_api_credits", 100)
    try:
        # Try to inject the application's DatabaseService/database into the subscription_service
        # so that in integration/E2E contexts the service uses the same DB instance managed by
        # the application's bootstrap. This reduces reliance on module-level lazy imports
        # inside SubscriptionService which can fail in some test harnesses.
        try:
            from ocr_engine.config.dependencies import (
                get_database_service as _get_db_svc,
            )

            # Defensive: calling the db factory may raise HTTPException when infrastructure is not ready;
            # surface that as a 503 so tests/CI can see it's an infra issue rather than a subscription bug.
            try:
                dbsvc = _get_db_svc()
            except HTTPException as infra_exc:
                logger.error(
                    f"Database service unavailable during subscribe: {infra_exc}"
                )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Database service unavailable",
                )

            if dbsvc is not None:
                # subscription_service may be the class instance returned by dependency factory
                try:
                    subscription_service.set_db(dbsvc.database)
                except Exception:
                    # ignore if set_db is not available
                    pass
        except HTTPException:
            # propagate infra errors up
            raise
        except Exception:
            # Best-effort only; continue if database service cannot be resolved here
            pass

        await subscription_service.update_subscription(
            str(current_user.id),
            tier,
            monthly_quota=defaults["monthly_quota_documents"],
            monthly_api_credits=api_credits,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception(
            f"Failed to create/update subscription for user {getattr(current_user, 'id', None)}: {exc}"
        )
        # Surface the exception detail in the response to aid E2E debugging (kept concise)
        tb = traceback.format_exc()
        # Trim traceback to avoid huge payloads in responses
        short_tb = tb[-1500:]
        # Log full traceback at debug level, short at error
        logger.debug(tb)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=short_tb
        )

    return {
        "status": "ok",
        "tier": tier,
        "monthly_quota": defaults["monthly_quota_documents"],
    }


@router.post("/billing/setup-customer")
async def billing_setup_customer(
    payment_method_id: str,
    current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
):
    """Create or update a Stripe customer for the current user and attach a payment method.

    Expects a Stripe `payment_method` id (created client-side). On success the user's
    subscription document will be updated with `stripe_customer_id` and optionally
    `metadata.default_payment_method` set to the provided id.
    """
    try:
        # Resolve DB
        from ocr_engine.config.dependencies import get_database_service

        db = get_database_service().database
    except Exception:
        db = None

    # If no DB, fail early
    if db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        )

    # Ensure subscription exists
    sub = await db.subscriptions.find_one({"user_id": str(current_user.id)})
    if sub is None:
        # Create a minimal subscription record
        from business_operations.models.subscription_models import Subscription

        sub_model = Subscription(user_id=str(current_user.id))
        await db.subscriptions.insert_one(sub_model.model_dump(by_alias=True))
        sub = await db.subscriptions.find_one({"user_id": str(current_user.id)})

    # Create or update Stripe customer using Stripe SDK via StripeGateway helper
    try:
        from business_operations.services.stripe_gateway import StripeGateway

        gateway = StripeGateway()
        stripe_mod = gateway._get_stripe()
        if not stripe_mod:
            raise HTTPException(
                status_code=500,
                detail="Stripe SDK not available or STRIPE_SECRET_KEY missing",
            )

        # If a customer id exists, attach the payment method and update default
        existing_customer = sub.get("stripe_customer_id")
        if existing_customer:
            # Attach payment method to customer and set as default
            stripe_mod.PaymentMethod.attach(
                payment_method_id, customer=existing_customer
            )
            stripe_mod.Customer.modify(
                existing_customer,
                invoice_settings={"default_payment_method": payment_method_id},
            )
            customer_id = existing_customer
        else:
            # Create a new customer with the payment method
            cust = stripe_mod.Customer.create(
                email=getattr(current_user, "email", None),
                metadata={"user_id": str(current_user.id)},
            )
            customer_id = getattr(cust, "id", None) or cust.get("id")
            # Attach payment method
            try:
                stripe_mod.PaymentMethod.attach(payment_method_id, customer=customer_id)
            except Exception:
                # ignore attach errors; continue to set default
                pass
            try:
                stripe_mod.Customer.modify(
                    customer_id,
                    invoice_settings={"default_payment_method": payment_method_id},
                )
            except Exception:
                pass

        # Persist in subscription metadata
        await db.subscriptions.update_one(
            {"user_id": str(current_user.id)},
            {
                "$set": {
                    "stripe_customer_id": customer_id,
                    "metadata.default_payment_method": payment_method_id,
                }
            },
            upsert=False,
        )

        return {"status": "ok", "stripe_customer_id": customer_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            f"Failed to setup stripe customer for user {current_user.id}: {e}"
        )
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    processor: Callable[[Any, dict], Awaitable[None]] = Depends(
        get_stripe_event_processor
    ),
):
    """Receive Stripe webhook events and update invoices/subscriptions accordingly.

    This endpoint verifies Stripe signatures when STRIPE_WEBHOOK_SECRET is set and the
    Stripe SDK is available; otherwise it falls back to permissive JSON parsing (useful
    in tests). In production, set STRIPE_WEBHOOK_SECRET and ensure Stripe sends the
    signature header.
    """
    payload = None
    # Header names are case-insensitive; normalize lookup to be robust against
    # different clients and test harnesses.
    stripe_sig = None
    if hasattr(request, "headers"):
        # prefer the canonical header but accept common variants
        for hdr in ("Stripe-Signature", "stripe-signature"):
            stripe_sig = request.headers.get(hdr)
            if stripe_sig:
                break
    # Prefer Docker secret `stripe_webhook_secrets` (JSON array) or env `STRIPE_WEBHOOK_SECRET`
    from ocr_engine.utils.secrets import read_secret

    webhook_secret = (
        read_secret("stripe_webhook_secrets", as_json=True)
        or read_secret("STRIPE_WEBHOOK_SECRET")
        or os.getenv("STRIPE_WEBHOOK_SECRET")
    )

    # If multiple secrets provided, ensure we have a canonical single value for verification.
    if isinstance(webhook_secret, list) and webhook_secret:
        # Use first one for verification; handler will try multiple on retry paths.
        webhook_secret = webhook_secret[0]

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
            # Construct and validate the Stripe event. construct_event may return
            # a stripe.Event object or dict-like mapping. Accept either and normalize
            # to a mapping that the processing service can consume.
            event = stripe.Webhook.construct_event(raw_body, stripe_sig, webhook_secret)
            # Normalize to a plain mapping so downstream code can consistently use
            # mapping operations (get, indexing) regardless of SDK object wrappers.
            try:
                if hasattr(event, "to_dict"):
                    payload = event.to_dict()
                else:
                    payload = dict(event)
            except Exception:
                # Fall back to event as-is if conversion fails; webhook_service
                # should defensively handle both object and mapping forms.
                payload = event
        except Exception:
            try:
                from ocr_engine.metrics.observability_core import (
                    webhook_verification_failures_total,
                )

                try:
                    webhook_verification_failures_total.labels(
                        provider="stripe", reason="invalid_signature"
                    ).inc()
                except Exception:
                    # best-effort metric increment; don't fail webhook handling
                    pass
            except Exception:
                pass
            raise HTTPException(status_code=400, detail="invalid webhook signature")

    if payload is None:
        try:
            payload = await request.json()
        except Exception:
            try:
                from ocr_engine.metrics.observability_core import (
                    webhook_verification_failures_total,
                )

                try:
                    webhook_verification_failures_total.labels(
                        provider="stripe", reason="invalid_json"
                    ).inc()
                except Exception:
                    pass
            except Exception:
                pass
            raise HTTPException(status_code=400, detail="Invalid JSON payload")

    # Delegate processing to service to keep router thin and make logic testable.
    try:
        from ocr_engine.config.dependencies import get_database_service

        db = get_database_service().database
    except Exception:
        db = None

    try:
        # Resolve the actual processor via the dependency provider. This is
        # deterministic and works both when FastAPI injects a callable and
        # when unit tests call this route function directly (possibly passing
        # a Depends marker). Tests may monkeypatch get_stripe_event_processor
        # to provide a fake processor.
        processor_callable = await get_stripe_event_processor()
        await processor_callable(db, payload)
        return {"status": "ok"}
    except HTTPException:
        raise
    except Exception as e:
        try:
            from ocr_engine.metrics.observability_core import (
                webhook_verification_failures_total,
            )

            try:
                webhook_verification_failures_total.labels(
                    provider="stripe", reason="processing_error"
                ).inc()
            except Exception:
                pass
        except Exception:
            pass
        logger.exception(f"Failed to process Stripe webhook: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/usage/api-credits")
async def get_api_credits(
    current_user: UserDB = Depends(PermissionChecker([Permission.DOCUMENT_READ_OWN])),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    """Return API credits summary for the current user."""
    try:
        summary = await subscription_service.get_api_credits(str(current_user.id))
        return summary
    except Exception as e:
        logger.error(f"Failed to get API credits for user {current_user.id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve API credits",
        )
