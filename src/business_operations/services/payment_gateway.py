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

    def charge(self, user_id: str, amount: float, currency: str = "USD") -> PaymentResult:
        """Attempt to charge the user. Returns a dict with keys: success(bool), transaction_id(str), error(str)

        This is a synchronous placeholder. In tests this class should be patched/mocked.
        """
        logger.debug(f"PaymentGateway.charge called for user {user_id} amount={amount} currency={currency}")
        return {"success": False, "transaction_id": None, "error": "No gateway configured"}


def get_default_gateway() -> "PaymentGateway":
    """Return a gateway implementation based on env configuration."""
    gateway = os.getenv('PAYMENT_GATEWAY', 'placeholder').lower()
    if gateway == 'stripe':
        try:
            from business_operations.services.stripe_gateway import StripeGateway
            return StripeGateway()
        except Exception:
            logger.warning("Stripe gateway requested but failed to import; falling back to placeholder")
            return PaymentGateway()
    return PaymentGateway()
