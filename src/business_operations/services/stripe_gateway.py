import logging
import os
import uuid
from typing import Any, Dict, Optional, Tuple

from business_operations.services.payment_gateway import PaymentResult
from ocr_engine.utils.secrets import read_secret

logger = logging.getLogger("business.operations.stripe")


class StripeGateway:
    """Minimal Stripe adapter skeleton.

    This adapter is intentionally small: it exposes a `charge` method that attempts to
    create a PaymentIntent (or charge) for a customer using a saved payment method.

    In production, fill in Stripe secret key in STRIPE_SECRET_KEY and webhook secret in
    STRIPE_WEBHOOK_SECRET. For tests we mock the stripe module.
    """

    def __init__(self, api_key: Optional[str] = None) -> None:
        # Prefer Docker secret `stripe_secret` then env `STRIPE_SECRET_KEY`
        self.api_key = (
            api_key
            or read_secret("stripe_secret")
            or read_secret("STRIPE_SECRET_KEY")
            or os.getenv("STRIPE_SECRET_KEY")
        )
        # Lazy import to make tests easier to monkeypatch
        self._stripe: Optional[Any] = None

    def _get_stripe(self) -> Optional[Any]:
        """Return the imported stripe module (cached) or None if not available.

        We purposely only catch ImportError here so unrelated exceptions bubble up during
        SDK initialization (which tests can surface).
        """
        if not self.api_key:
            logger.warning("Stripe API key missing; cannot initialize Stripe SDK")
            return None
        if self._stripe is None:
            try:
                import stripe  # type: ignore

                stripe.api_key = self.api_key
                self._stripe = stripe
            except ImportError as e:
                logger.warning(f"Stripe module not available: {e}")
                self._stripe = None
        return self._stripe

    def _build_intent_payload(
        self,
        user_id: str,
        amount: float,
        currency: str,
        payment_method: Optional[str],
        customer_id: Optional[str],
        metadata: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        intent_data: Dict[str, Any] = {
            "amount": int(round(amount * 100)),  # in minor units
            "currency": currency.lower(),
            "metadata": {"user_id": user_id, **(metadata or {})},
            "confirm": True,
            "capture_method": "automatic",
        }
        if payment_method:
            intent_data["payment_method"] = payment_method
        if customer_id:
            intent_data["customer"] = customer_id
        return intent_data

    def _extract_intent_fields(
        self, intent: Any
    ) -> Tuple[Optional[str], Optional[str]]:
        # Support dicts or stripe objects
        status = getattr(intent, "status", None)
        tx_id = getattr(intent, "id", None)
        if status is None and isinstance(intent, dict):
            status = intent.get("status")
        if tx_id is None and isinstance(intent, dict):
            tx_id = intent.get("id")
        return status, tx_id

    def charge(
        self,
        user_id: str,
        amount: float,
        currency: str = "GBP",
        *,
        payment_method: Optional[str] = None,
        customer_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> PaymentResult:
        """Attempt to charge a customer using Stripe.

        Returns dict with keys success, transaction_id, error.
        payment_method/customer_id are optional identifiers for saved payment info. metadata is attached to the PaymentIntent.
        idempotency_key may be provided; if absent we generate one for safety.
        """
        stripe = self._get_stripe()
        if not stripe:
            return {
                "success": False,
                "transaction_id": None,
                "error": "stripe-sdk-not-available",
            }

        if amount <= 0:
            return {"success": False, "transaction_id": None, "error": "invalid-amount"}

        try:
            intent_data = self._build_intent_payload(
                user_id, amount, currency, payment_method, customer_id, metadata
            )
            request_opts: Dict[str, Any] = {
                "idempotency_key": idempotency_key or f"pi_{user_id}_{uuid.uuid4().hex}"
            }

            # Create a PaymentIntent (tests may stub stripe.PaymentIntent.create)
            intent = stripe.PaymentIntent.create(**intent_data, **request_opts)
            status, tx = self._extract_intent_fields(intent)

            if status in ("succeeded", "requires_capture"):
                return {"success": True, "transaction_id": tx, "error": None}

            return {
                "success": False,
                "transaction_id": tx,
                "error": f"unexpected_status:{status}",
            }

        except (
            Exception
        ) as exc:  # pragma: no cover - defensive guard to avoid leaking stripe exceptions
            # If stripe SDK defined a specific error type, try to extract human-friendly info
            try:
                stripe_error_cls = getattr(self._stripe or stripe, "error", None)
                StripeError = (
                    getattr(stripe_error_cls, "StripeError")
                    if stripe_error_cls is not None
                    else None
                )
            except Exception:
                StripeError = None

            if StripeError is not None and isinstance(exc, StripeError):
                # StripeError often contains .user_message or .code
                error_code = getattr(exc, "code", None) or getattr(
                    exc, "user_message", None
                )
                message = error_code or str(exc)
            else:
                message = str(exc)

            logger.exception(f"Stripe charge failed: {message}")
            return {"success": False, "transaction_id": None, "error": message}
