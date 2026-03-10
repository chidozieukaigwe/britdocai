import logging
import os
from typing import Any, Dict, Optional, Protocol, TypedDict, runtime_checkable

from ocr_engine.utils.secrets import read_secret

logger = logging.getLogger("business.operations.payment")


class PaymentResult(TypedDict):
    """Return shape from payment gateway implementations.

    Kept as a TypedDict for backwards compatibility with existing code and tests.
    Fields:
      - success: whether the payment attempt succeeded
      - transaction_id: gateway transaction identifier (or None)
      - error: machine-friendly error string or None
    """

    success: bool
    transaction_id: Optional[str]
    error: Optional[str]


@runtime_checkable
class PaymentGatewayProtocol(Protocol):
    """Protocol describing the canonical payment gateway interface used across the app.

    Implementations (including test doubles) should conform to this signature. Use
    keyword arguments in callers to be explicit about optional fields.
    """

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
        ...


class PaymentGateway(PaymentGatewayProtocol):
    """Simple, opinionated payment gateway base used as a placeholder in tests/dev.

    Production systems should provide a concrete implementation that conforms to
    :class:`PaymentGatewayProtocol` (for example, a Stripe-backed gateway).

    Test doubles should implement the same ``charge`` signature and return a
    mapping compatible with :class:`PaymentResult`.
    """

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
        return {
            "success": False,
            "transaction_id": None,
            "error": "No gateway configured",
        }


def get_default_gateway() -> "PaymentGateway":
    """Return a gateway implementation based on env configuration.

    Uses PAYMENT_GATEWAY to select backend. Stripe is returned when requested and a
    STRIPE_SECRET_KEY is present; otherwise falls back to the placeholder gateway to
    avoid import failures during local dev/test.
    """
    gateway_env = os.getenv("PAYMENT_GATEWAY", "placeholder").lower()
    # Prefer docker secret `stripe_secret` then secret `STRIPE_SECRET_KEY` then env fallback
    stripe_key = (
        read_secret("stripe_secret")
        or read_secret("STRIPE_SECRET_KEY")
        or os.getenv("STRIPE_SECRET_KEY")
    )

    if gateway_env == "stripe":
        if not stripe_key:
            logger.warning(
                "PAYMENT_GATEWAY=stripe but STRIPE_SECRET_KEY is missing; using placeholder gateway"
            )
            return PaymentGateway()
        try:
            from business_operations.services.stripe_gateway import \
                StripeGateway

            # See implementation at src/business_operations/services/stripe_gateway.py
            logger.info("Using Stripe gateway from PAYMENT_GATEWAY setting")
            return StripeGateway(api_key=stripe_key)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(
                "Stripe gateway requested but failed to import; falling back to placeholder",
                exc_info=exc,
            )
            return PaymentGateway()

    logger.debug(
        "Using placeholder payment gateway", extra={"PAYMENT_GATEWAY": gateway_env}
    )
    return PaymentGateway()
