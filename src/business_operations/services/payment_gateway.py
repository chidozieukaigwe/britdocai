from typing import Dict, Any, TypedDict, Optional
import logging
import os

logger = logging.getLogger("business.operations.payment")


class PaymentResult(TypedDict):
    success: bool
    transaction_id: Optional[str]
    error: Optional[str]


class PaymentGateway:
    """Simple payment gateway interface - in production replace with real gateway integration."""

    def charge(
        self,
        user_id: str,
        amount: float,
        currency: str = "GBP",
        *,
        customer_id: Optional[str] = None,
        payment_method: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> PaymentResult:
        """Attempt to charge the user.

        Returns a dict with keys: success(bool), transaction_id(str), error(str).
        Subclasses can use extra kwargs (customer_id, payment_method, metadata, idempotency_key).
        """
        logger.debug(
            "PaymentGateway.charge called",
            extra={
                "user_id": user_id,
                "amount": amount,
                "currency": currency,
                "customer_id": customer_id,
                "payment_method": payment_method,
                "metadata": metadata or {},
                "idempotency_key": idempotency_key,
            },
        )
        return {"success": False, "transaction_id": None, "error": "No gateway configured"}


def get_default_gateway() -> "PaymentGateway":
    """Return a gateway implementation based on env configuration.

    Uses PAYMENT_GATEWAY to select backend. Stripe is returned when requested and a
    STRIPE_SECRET_KEY is present; otherwise falls back to the placeholder gateway to
    avoid import failures during local dev/test.
    """
    gateway_env = os.getenv('PAYMENT_GATEWAY', 'placeholder').lower()
    stripe_key = os.getenv('STRIPE_SECRET_KEY')

    if gateway_env == 'stripe':
        if not stripe_key:
            logger.warning("PAYMENT_GATEWAY=stripe but STRIPE_SECRET_KEY is missing; using placeholder gateway")
            return PaymentGateway()
        try:
            from business_operations.services.stripe_gateway import StripeGateway
            logger.info("Using Stripe gateway from PAYMENT_GATEWAY setting")
            return StripeGateway(api_key=stripe_key)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Stripe gateway requested but failed to import; falling back to placeholder", exc_info=exc)
            return PaymentGateway()

    logger.debug("Using placeholder payment gateway", extra={"PAYMENT_GATEWAY": gateway_env})
    return PaymentGateway()
