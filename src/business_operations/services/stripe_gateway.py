import os
import logging
from typing import Optional
from business_operations.services.payment_gateway import PaymentResult

logger = logging.getLogger("business.operations.stripe")


class StripeGateway:
    """Minimal Stripe adapter skeleton.

    This adapter is intentionally small: it exposes a `charge` method that attempts to
    create a PaymentIntent (or charge) for a customer using a saved payment method.

    In production, fill in Stripe secret key in STRIPE_SECRET_KEY and webhook secret in
    STRIPE_WEBHOOK_SECRET. For tests we mock the stripe module.
    """

    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv('STRIPE_SECRET_KEY')
        # Lazy import to make tests easier to monkeypatch
        self._stripe = None

    def _get_stripe(self):
        if not self.api_key:
            logger.warning("Stripe API key missing; cannot initialize Stripe SDK")
            return None
        if self._stripe is None:
            try:
                import stripe
                stripe.api_key = self.api_key
                self._stripe = stripe
            except Exception as e:
                logger.warning(f"Stripe module not available: {e}")
                self._stripe = None
        return self._stripe

    def charge(self, user_id: str, amount: float, currency: str = 'GBP', payment_method: Optional[str] = None) -> PaymentResult:
        """Attempt to charge a customer using Stripe. Returns dict with keys success, transaction_id, error.

        payment_method is an optional identifier for a saved payment method. If not provided, the method
        attempts to create a one-off PaymentIntent (requires additional confirmation in real-world).
        """
        stripe = self._get_stripe()
        if not stripe:
            return {"success": False, "transaction_id": None, "error": "stripe-sdk-not-available"}

        try:
            # Use PaymentIntents API (simplified). In production, you'd handle client confirmations and 3DS.
            intent_data = {
                'amount': int(round(amount * 100)),  # in pence
                'currency': currency.lower(),
                'metadata': {'user_id': user_id},
                'confirm': True,
                'capture_method': 'automatic'
            }
            if payment_method:
                intent_data['payment_method'] = payment_method
            # In many setups you'd set customer and use saved payment methods

            intent = stripe.PaymentIntent.create(**intent_data)

            status = getattr(intent, 'status', intent.get('status') if isinstance(intent, dict) else None)
            tx = getattr(intent, 'id', intent.get('id') if isinstance(intent, dict) else None)

            if status in ('succeeded', 'requires_capture'):
                return {"success": True, "transaction_id": tx, "error": None}

            return {"success": False, "transaction_id": tx, "error": f"unexpected_status:{status}"}

        except Exception as e:
            logger.exception(f"Stripe charge failed: {e}")
            return {"success": False, "transaction_id": None, "error": str(e)}
