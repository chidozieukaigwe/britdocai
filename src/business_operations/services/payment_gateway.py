from typing import Dict, Any
import logging

logger = logging.getLogger("business.operations.payment")


class PaymentGateway:
    """Simple payment gateway interface - in production replace with real gateway integration."""

    def charge(self, user_id: str, amount: float, currency: str = "USD") -> Dict[str, Any]:
        """Attempt to charge the user. Returns a dict with keys: success(bool), transaction_id(str), error(str)

        This is a synchronous placeholder. In tests this class should be patched/mocked.
        """
        # Placeholder: never actually charges. Raise NotImplementedError in default to force mocks in tests.
        logger.debug(f"PaymentGateway.charge called for user {user_id} amount={amount} currency={currency}")
        return {"success": False, "transaction_id": None, "error": "No gateway configured"}

