from datetime import datetime, timezone
from typing import Any, Dict
import logging

from business_operations.services.notification_service import NotificationService

logger = logging.getLogger("business.operations.webhook")


async def process_stripe_event(db: Any, payload: Dict[str, Any]) -> None:
    """Process a Stripe webhook payload against the provided database object.

    This function assumes an async Motor-like `db` with async collection methods.
    Tests should provide AsyncMock/async-friendly fakes for DB and NotificationService.
    """
    if not payload:
        return

    event_type = payload.get('type')
    data_obj = payload.get('data', {}).get('object', {})

    # Use timezone-aware datetimes for recorded attempts
    now = datetime.now(timezone.utc)

    try:
        if event_type == 'invoice.payment_succeeded':
            metadata = data_obj.get('metadata', {}) or {}
            invoice_number = metadata.get('invoice_number') or data_obj.get('number')
            user_id = metadata.get('user_id')
            tx_id = data_obj.get('id') or data_obj.get('payment_intent')

            if db is None:
                logger.debug("process_stripe_event: DB not provided; skipping persistence for payment_succeeded event")
                return

            invoice = None
            if invoice_number:
                invoice = await db.billing_invoices.find_one({'invoice_number': invoice_number})
            if not invoice and user_id:
                invoice = await db.billing_invoices.find_one({'user_id': user_id, 'billing_cycle': metadata.get('billing_cycle')})
            if not invoice and user_id:
                invoice = await db.billing_invoices.find_one(
                    {'user_id': user_id, 'status': {'$in': ['due', 'draft']}}, sort=[('created_at', -1)]
                )

            if invoice:
                # Idempotency: skip if we already have an attempt with the same transaction id
                existing_attempts = invoice.get('payment_attempts', []) or []
                if any(a.get('transaction_id') == tx_id for a in existing_attempts if a):
                    logger.debug(f"Duplicate webhook received for tx {tx_id}; skipping duplicate recording")
                    return

                attempt = {'timestamp': now, 'success': True, 'transaction_id': tx_id, 'error': None}
                await db.billing_invoices.update_one({'_id': invoice['_id']}, {'$push': {'payment_attempts': attempt}, '$set': {'status': 'paid'}})
                try:
                    await db.subscriptions.update_one({'user_id': invoice.get('user_id')}, {'$set': {'pending_overage_amount': 0, 'pending_overage_units': 0}})
                except Exception:
                    logger.debug("No subscription to clear pending overage for")

        elif event_type == 'invoice.payment_failed':
            metadata = data_obj.get('metadata', {}) or {}
            invoice_number = metadata.get('invoice_number') or data_obj.get('number')
            user_id = metadata.get('user_id')
            tx_id = data_obj.get('id') or data_obj.get('payment_intent')

            if db is None:
                logger.debug("process_stripe_event: DB not provided; skipping persistence for payment_failed event")
                return

            invoice = None
            if invoice_number:
                invoice = await db.billing_invoices.find_one({'invoice_number': invoice_number})
            if not invoice and user_id:
                invoice = await db.billing_invoices.find_one({'user_id': user_id, 'billing_cycle': metadata.get('billing_cycle')})
            if invoice:
                # Idempotency: skip if we already have an attempt with the same transaction id
                existing_attempts = invoice.get('payment_attempts', []) or []
                if any(a.get('transaction_id') == tx_id for a in existing_attempts if a):
                    logger.debug(f"Duplicate webhook received for tx {tx_id}; skipping duplicate failure recording")
                    return

                attempt_number = len(invoice.get('payment_attempts', []) or []) + 1
                attempt = {'timestamp': now, 'success': False, 'transaction_id': tx_id, 'error': 'payment_failed', 'attempt_number': attempt_number}
                await db.billing_invoices.update_one({'_id': invoice['_id']}, {'$push': {'payment_attempts': attempt}, '$set': {'status': 'due'}})
                try:
                    notif = NotificationService()
                    await notif.notify_payment_failed(invoice.get('user_id'), invoice.get('invoice_number'), attempt_number, float(invoice.get('total_amount', 0)), attempt.get('error'))
                except Exception:
                    logger.warning("Failed to send payment failure notification from webhook")

        elif event_type in ('customer.subscription.updated', 'subscription.updated'):
            metadata = data_obj.get('metadata', {}) or {}
            user_id = metadata.get('user_id') or data_obj.get('customer')
            status = data_obj.get('status')
            plan = None
            if 'items' in data_obj and isinstance(data_obj['items'], dict):
                try:
                    plan = data_obj['items']['data'][0]['price']['id']
                except Exception:
                    plan = None

            if db is None:
                logger.debug("process_stripe_event: DB not provided; skipping subscription update")
                return

            if user_id:
                update = {}
                if status:
                    update['payment_status'] = status
                if plan:
                    update['plan'] = plan
                if update:
                    await db.subscriptions.update_one({'user_id': user_id}, {'$set': update}, upsert=False)

    except Exception as e:
        logger.exception(f"Failed to process stripe event in service: {e}")
        # Reraise to let callers/tests decide how to handle failures.
        raise
