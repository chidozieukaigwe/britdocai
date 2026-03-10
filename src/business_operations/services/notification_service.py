import logging
from typing import Any, Dict

logger = logging.getLogger("business.operations.notification")


class NotificationService:
    """Simple notification service.

    In production this would integrate with an email/SMS provider. For now it logs the notification
    and provides a stable API that can be mocked in tests.
    """

    def __init__(self):
        pass

    async def notify_payment_failed(
        self,
        user_id: str,
        invoice_number: str,
        attempt_number: int,
        amount: float,
        error: str = None,
    ) -> Dict[str, Any]:
        """Notify relevant parties that a payment attempt failed for an invoice.

        Returns a dict with status for test assertions.
        """
        # Placeholder implementation: log and return a status dict
        logger.warning(
            f"Payment failed for user={user_id} invoice={invoice_number} attempt={attempt_number} amount={amount} error={error}"
        )
        # In real implementation, send an email to finance/admin and optionally the customer
        return {
            "notified": True,
            "user_id": user_id,
            "invoice_number": invoice_number,
            "attempt": attempt_number,
        }
