from typing import Dict, Any
import logging
import os

logger = logging.getLogger("business.operations.payment")


class PaymentGateway:
    """Simple payment gateway interface - in production replace with real gateway integration."""

    def charge(self, user_id: str, amount: float, currency: str = "USD") -> Dict[str, Any]:
        """Attempt to charge the user. Returns a dict with keys: success(bool), transaction_id(str), error(str)

        This is a synchronous placeholder. In tests this class should be patched/mocked.
        """
        logger.debug(f"PaymentGateway.charge called for user {user_id} amount={amount} currency={currency}")
        return {"success": False, "transaction_id": None, "error": "No gateway configured"}


def get_default_gateway():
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
