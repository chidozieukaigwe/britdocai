import logging
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import sentry_sdk
from pymongo.errors import DuplicateKeyError

from business_operations.models.usage_models import BillingInvoice
from business_operations.services.payment_gateway import PaymentGateway
from ocr_engine.config.dependencies import get_database_service

# Optional metrics - best-effort to import so service remains functional if metrics are missing
try:
    from ocr_engine.metrics.observability_core import (
        invoice_created_total,
        payment_attempts_total,
    )
except Exception:  # pragma: no cover - metrics optional
    invoice_created_total = None
    payment_attempts_total = None

logger = logging.getLogger("business.operations.billing")


class BillingService:
    """Service for handling billing and invoicing"""

    # Optional injected DB (tests/Celery tasks can set this)
    db: Any = None

    def _get_db(self):
        """Return the database to use for operations.

        Preference order:
        1. self.db (allows tests or Celery tasks to inject an AsyncIOMotorDatabase)
        2. the application DatabaseService via get_database_service().database
        """
        # Explicitly check for None to avoid evaluating Motor/PyMongo DB objects in a boolean context
        if getattr(self, "db", None) is not None:
            return self.db
        return get_database_service().database

    async def generate_invoice(
        self, user_id: str, billing_cycle: str, db: Any = None
    ) -> Optional[BillingInvoice]:
        """Generate invoice for a user's billing cycle"""
        try:
            # Avoid evaluating DB objects in boolean context (Motor/PyMongo raise on bool())
            if db is None:
                db = self._get_db()

            # Get usage records for the billing cycle
            usage_query = {"user_id": user_id, "billing_cycle": billing_cycle}
            logger.debug("Querying usage_records", extra={"query": usage_query})
            usage_records = await db.usage_records.find(usage_query).to_list(
                length=1000
            )

            # If no usage records exist, check subscription for pending overage and create invoice from that
            if not usage_records:
                logger.info(
                    f"No usage records found for user {user_id} in cycle {billing_cycle}, checking subscription pending overage"
                )
                sub = await db.subscriptions.find_one({"user_id": user_id})
                logger.debug(
                    "Queried subscription for pending overage",
                    extra={"user_id": user_id, "subscription_found": bool(sub)},
                )
                pending_amount = 0
                if sub is not None:
                    pending_amount = sub.get("pending_overage_amount", 0) or 0

                if pending_amount <= 0:
                    logger.info(
                        f"No chargeable usage or pending overage for user {user_id} in cycle {billing_cycle}"
                    )
                    return None

                # Build a synthetic usage record list from pending overage
                total_amount = float(pending_amount)
                usage_record_ids = []
            else:
                # Calculate total amount from usage records
                total_amount = sum(record["total_cost"] for record in usage_records)
                usage_record_ids = [str(record["_id"]) for record in usage_records]

            if total_amount <= 0:
                logger.info(
                    f"No chargeable usage for user {user_id} in cycle {billing_cycle}"
                )
                return None

            # Get user to determine client context
            user = await db.users.find_one({"_id": user_id})
            client_id = user.get("client_id") if user is not None else None

            # Calculate period dates
            period_start = datetime.strptime(billing_cycle + "-01", "%Y-%m-%d")
            if period_start.month == 12:
                period_end = datetime(period_start.year + 1, 1, 1) - timedelta(days=1)
            else:
                period_end = datetime(
                    period_start.year, period_start.month + 1, 1
                ) - timedelta(days=1)

            # Create invoice
            invoice = BillingInvoice(
                user_id=user_id,
                client_id=client_id,
                invoice_number=f"INV-{uuid.uuid4().hex[:8].upper()}",
                billing_cycle=billing_cycle,
                period_start=period_start,
                period_end=period_end,
                total_amount=total_amount,
                usage_records=[str(record["_id"]) for record in usage_records],
                due_date=datetime.now() + timedelta(days=30),
            )

            # Add an idempotency key to make invoice creation idempotent across concurrent callers
            invoice_doc = invoice.model_dump(by_alias=True)
            invoice_doc.setdefault("status", "draft")
            invoice_doc.setdefault("payment_attempts", [])
            invoice_doc.setdefault("invoice_key", f"{user_id}:{billing_cycle}")

            # Save to database
            # Ensure usage_records list uses the computed ids (could be empty for pending overage invoices)
            invoice.usage_records = usage_record_ids
            # Add initial status and attempts to invoice doc
            # Attempt to insert; if a concurrent process created the same invoice_key,
            # treat the DuplicateKeyError as "already created" and load the existing doc.
            try:
                # Attempt insert with small retry/backoff for transient DB errors
                import asyncio

                from pymongo.errors import AutoReconnect, WriteError

                result = None
                max_attempts = 3
                for attempt in range(1, max_attempts + 1):
                    try:
                        result = await db.billing_invoices.insert_one(invoice_doc)
                        logger.info(
                            f"Invoice generated for user {user_id}",
                            extra={
                                "user_id": user_id,
                                "invoice_number": invoice.invoice_number,
                                "total_amount": total_amount,
                                "billing_cycle": billing_cycle,
                                "action": "invoice_generated",
                            },
                        )
                        # Record invoice creation metric
                        try:
                            if invoice_created_total:
                                invoice_created_total.inc()
                        except Exception:
                            logger.debug(
                                "Failed to increment invoice_created_total",
                                exc_info=True,
                            )
                        break
                    except (WriteError, AutoReconnect) as _e:
                        logger.warning(
                            "Transient DB error inserting invoice (attempt %s/%s) for %s: %s",
                            attempt,
                            max_attempts,
                            user_id,
                            _e,
                        )
                        if attempt == max_attempts:
                            logger.exception(
                                "Failed to insert invoice for %s after retries", user_id
                            )
                            raise
                        await asyncio.sleep(0.05 * (2**attempt))
            except DuplicateKeyError:
                # Another process created the invoice with same invoice_key; load it
                existing = await db.billing_invoices.find_one(
                    {"invoice_key": invoice_doc.get("invoice_key")}
                )
                if existing is None:
                    logger.error(
                        "DuplicateKeyError on insert but unable to find existing invoice"
                    )
                    return None
                # Emulate an insert result for downstream logic

                class _R:
                    pass

                result = _R()
                result.inserted_id = existing.get("_id")
                # Update invoice model to reflect existing doc
                try:
                    invoice = BillingInvoice(**existing)
                except Exception:
                    # Best-effort: keep original invoice object
                    pass
            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.error(f"Failed to insert invoice document: {e}")
                return None

            # If this invoice was created from pending overage, clear pending fields
            try:
                if usage_record_ids == []:
                    await db.subscriptions.update_one(
                        {"user_id": user_id},
                        {
                            "$set": {
                                "pending_overage_amount": 0,
                                "pending_overage_units": 0,
                            }
                        },
                    )
            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.warning(f"Failed to reset pending overage for user {user_id}")

            # Payment attempt flow (rudimentary)
            billing_enabled = os.getenv("BILLING_ENABLED", "false").lower() == "true"
            if billing_enabled:
                try:
                    # Instantiate PaymentGateway dynamically so tests can monkeypatch the module
                    # Use factory to obtain configured gateway (placeholder or stripe)
                    try:
                        from business_operations.services.payment_gateway import (
                            get_default_gateway,
                        )

                        gateway = get_default_gateway()
                    except Exception:
                        gateway = PaymentGateway()

                    # Prefer charging the configured payment/customer on the subscription
                    try:
                        sub = None
                        try:
                            sub = (
                                await db.subscriptions.find_one({"user_id": user_id})
                                if db is not None
                                else None
                            )
                        except Exception:
                            sub = None

                        customer_id = None
                        payment_method = None
                        if sub is not None:
                            customer_id = sub.get("stripe_customer_id")
                            # Allow payment method override stored in subscription metadata
                            meta = sub.get("metadata", {}) or {}
                            payment_method = meta.get("default_payment_method")

                        charge_result = gateway.charge(
                            user_id,
                            float(total_amount),
                            invoice_doc.get("currency", "GBP"),
                            metadata={
                                "invoice_number": invoice.invoice_number,
                                "billing_cycle": billing_cycle,
                                "user_id": user_id,
                                "client_id": client_id,
                            },
                            idempotency_key=invoice.invoice_number,
                            customer_id=customer_id,
                            payment_method=payment_method,
                        )
                    except Exception as e:
                        sentry_sdk.capture_exception(e)
                        logger.exception(f"Payment gateway charge failed: {e}")
                        charge_result = {
                            "success": False,
                            "transaction_id": None,
                            "error": str(e),
                        }
                    # Record attempt
                    attempt = {
                        "timestamp": datetime.now(),
                        "success": bool(charge_result.get("success")),
                        "transaction_id": charge_result.get("transaction_id"),
                        "error": charge_result.get("error"),
                    }
                    doc_id = result.inserted_id if "result" in locals() else None
                    if doc_id is None:
                        logger.warning(
                            f"No invoice _id available to record payment attempt for user {user_id}"
                        )
                    else:
                        await db.billing_invoices.update_one(
                            {"_id": doc_id}, {"$push": {"payment_attempts": attempt}}
                        )

                        # Payment attempt metric
                        try:
                            if payment_attempts_total:
                                payment_attempts_total.labels(
                                    outcome=(
                                        "success" if attempt["success"] else "failure"
                                    )
                                ).inc()
                        except Exception:
                            logger.debug(
                                "Failed to increment payment_attempts_total",
                                exc_info=True,
                            )

                        if attempt["success"]:
                            await db.billing_invoices.update_one(
                                {"_id": doc_id}, {"$set": {"status": "paid"}}
                            )
                            invoice.status = "paid"
                        else:
                            # leave as due
                            await db.billing_invoices.update_one(
                                {"_id": doc_id}, {"$set": {"status": "due"}}
                            )
                            invoice.status = "due"
                except Exception as e:
                    sentry_sdk.capture_exception(e)
                    logger.exception(
                        f"Payment attempt failed for invoice {invoice.invoice_number}: {e}"
                    )

            return invoice

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(
                f"Failed to generate invoice: {e}",
                extra={
                    "user_id": user_id,
                    "billing_cycle": billing_cycle,
                    "action": "invoice_generation_error",
                    "error": str(e),
                },
            )
            return None

    async def get_invoice(self, invoice_number: str) -> Optional[BillingInvoice]:
        """Get invoice by number"""
        try:
            db = self._get_db()

            invoice_data = await db.billing_invoices.find_one(
                {"invoice_number": invoice_number}
            )
            if invoice_data:
                return BillingInvoice(**invoice_data)
            return None

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to get invoice: {e}")
            return None

    async def get_user_invoices(
        self, user_id: str, limit: int = 10
    ) -> List[BillingInvoice]:
        """Get invoices for a user"""
        try:
            db = self._get_db()

            invoices_data = (
                await db.billing_invoices.find({"user_id": user_id})
                .sort("created_at", -1)
                .limit(limit)
                .to_list(length=limit)
            )

            return [BillingInvoice(**invoice) for invoice in invoices_data]

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to get user invoices: {e}")
            return []

    async def generate_invoices_for_billing_cycle(
        self, billing_cycle: str
    ) -> Dict[str, Any]:
        """Generate invoices for subscriptions with pending overages or paid tiers.

        Returns a summary dict {created: int, errors: list}
        """
        # If billing_cycle is not provided, default to the current month (YYYY-MM)
        if not billing_cycle:
            from datetime import datetime

            billing_cycle = datetime.now().strftime("%Y-%m")

        logger.info(
            "Starting generate_invoices_for_billing_cycle",
            extra={"billing_cycle": billing_cycle},
        )

        # Allow caller to inject db by setting svc.db or passing a param in future; try self.db then dependency
        db = getattr(self, "db", None)
        if db is None:
            try:
                db = get_database_service().database
            except Exception:
                logger.error("Database not available for invoicing")
                raise

        # Find subscriptions with pending overage or paid tiers
        cursor = db.subscriptions.find(
            {"$or": [{"pending_overage_amount": {"$gt": 0}}, {"tier": {"$ne": "free"}}]}
        )
        subs = await cursor.to_list(length=1000)
        logger.info(
            "Found subscriptions for invoicing",
            extra={"billing_cycle": billing_cycle, "subscriptions": len(subs)},
        )

        created = 0
        errors: List[Dict[str, Any]] = []

        for s in subs:
            try:
                logger.info(
                    "Processing subscription for invoicing",
                    extra={
                        "user_id": s.get("user_id"),
                        "tier": s.get("tier"),
                        "pending_overage_amount": s.get("pending_overage_amount"),
                    },
                )
                uid = s.get("user_id")

                # Avoid duplicate invoices
                existing_query = {"user_id": uid, "billing_cycle": billing_cycle}
                logger.debug(
                    "Checking for existing invoice", extra={"query": existing_query}
                )
                existing = await db.billing_invoices.find_one(existing_query)
                if existing:
                    logger.info(
                        f"Skipping invoice for {uid} cycle {billing_cycle} - already exists"
                    )
                    continue

                # Build items from usage_records or pending_overage_amount
                pending = s.get("pending_overage_amount", 0) or 0
                # Invoice generation will check usage_records or pending overage
                invoice = await self.generate_invoice(uid, billing_cycle, db=db)
                if invoice:
                    created += 1
            except Exception as e:
                logger.exception(
                    f"Failed to generate invoice for {s.get('user_id')}: {e}"
                )
                errors.append({"user_id": s.get("user_id"), "error": str(e)})

        return {"created": created, "errors": errors}

    async def _attempt_charge_invoice(
        self, invoice_doc: Dict[str, Any], db: Any
    ) -> Dict[str, Any]:
        """Attempt to charge an invoice and record the payment attempt in the DB.

        Returns a dict with keys: success (bool), transaction_id (str|None), error (str|None)
        """
        try:
            try:
                from business_operations.services.payment_gateway import (
                    get_default_gateway,
                )

                gateway = get_default_gateway()
            except Exception:
                gateway = PaymentGateway()

            # Determine attempt number (1-based)
            attempts = invoice_doc.get("payment_attempts", []) or []
            attempt_number = len(attempts) + 1

            # Attempt to use subscription's configured Stripe customer/payment method when retrying
            customer_id = None
            payment_method = None
            try:
                try:
                    sub = (
                        await db.subscriptions.find_one(
                            {"user_id": invoice_doc.get("user_id")}
                        )
                        if db is not None
                        else None
                    )
                except Exception:
                    sub = None
                if sub is not None:
                    customer_id = sub.get("stripe_customer_id")
                    meta = sub.get("metadata", {}) or {}
                    payment_method = meta.get("default_payment_method")
            except Exception:
                # Best-effort only; continue without customer/payment info
                customer_id = None
                payment_method = None

            charge_result = gateway.charge(
                invoice_doc.get("user_id"),
                float(invoice_doc.get("total_amount", 0)),
                invoice_doc.get("currency", "GBP"),
                metadata={
                    "invoice_number": invoice_doc.get("invoice_number"),
                    "billing_cycle": invoice_doc.get("billing_cycle"),
                    "user_id": invoice_doc.get("user_id"),
                    "attempt_number": attempt_number,
                },
                idempotency_key=f"retry-{invoice_doc.get('invoice_number')}-{attempt_number}",
                customer_id=customer_id,
                payment_method=payment_method,
            )

            attempt = {
                "timestamp": datetime.now(),
                "attempt_number": attempt_number,
                "success": bool(charge_result.get("success")),
                "transaction_id": charge_result.get("transaction_id"),
                "error": charge_result.get("error"),
            }
            await db.billing_invoices.update_one(
                {"_id": invoice_doc["_id"]}, {"$push": {"payment_attempts": attempt}}
            )

            # Payment attempt metric
            try:
                if payment_attempts_total:
                    payment_attempts_total.labels(
                        outcome=("success" if attempt["success"] else "failure")
                    ).inc()
            except Exception:
                logger.debug(
                    "Failed to increment payment_attempts_total", exc_info=True
                )

            if attempt["success"]:
                await db.billing_invoices.update_one(
                    {"_id": invoice_doc["_id"]}, {"$set": {"status": "paid"}}
                )
                return {
                    "success": True,
                    "transaction_id": attempt["transaction_id"],
                    "error": None,
                }
            else:
                # leave as 'due'
                await db.billing_invoices.update_one(
                    {"_id": invoice_doc["_id"]}, {"$set": {"status": "due"}}
                )
                # Notify about failed attempt (fire-and-forget)
                try:
                    from business_operations.services.notification_service import (
                        NotificationService,
                    )

                    notif = NotificationService()
                    # schedule notification asynchronously if running inside event loop; here we'll await
                    await notif.notify_payment_failed(
                        invoice_doc.get("user_id"),
                        invoice_doc.get("invoice_number"),
                        attempt_number,
                        float(invoice_doc.get("total_amount", 0)),
                        attempt.get("error"),
                    )
                except Exception:
                    logger.warning("Failed to send payment failure notification")
                return {
                    "success": False,
                    "transaction_id": attempt["transaction_id"],
                    "error": attempt["error"],
                }

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.exception(
                f"Payment attempt exception for invoice {invoice_doc.get('invoice_number')}: {e}"
            )
            return {"success": False, "transaction_id": None, "error": str(e)}

    async def retry_due_invoices(self, max_retries: int = None) -> Dict[str, Any]:
        """Retry charging invoices that are currently in 'due' status.

        - max_retries: if set, only retry invoices with fewer than this number of attempts.
        Returns summary {'retried': int, 'paid': int, 'failed': int}
        """
        # Read config from environment if not provided
        env_max = os.getenv("BILLING_MAX_RETRIES")
        env_backoff = os.getenv("BILLING_RETRY_BACKOFF_SECONDS")
        try:
            cfg_max_retries = int(env_max) if env_max is not None else 3
        except Exception:
            cfg_max_retries = 3
        try:
            # default 1 hour
            cfg_backoff = int(env_backoff) if env_backoff is not None else 3600
        except Exception:
            cfg_backoff = 3600

        if max_retries is None:
            max_retries = cfg_max_retries

        db = getattr(self, "db", None)
        if db is None:
            try:
                db = get_database_service().database
            except Exception:
                logger.error("Database not available for retrying invoices")
                return {"retried": 0, "paid": 0, "failed": 0}

        # Fetch candidate due invoices
        cursor = db.billing_invoices.find({"status": "due"})
        invoices = await cursor.to_list(length=1000)

        retried = 0
        paid = 0
        failed = 0

        now = datetime.now()

        for inv in invoices:
            attempts = inv.get("payment_attempts", []) or []
            num_attempts = len(attempts)
            # Skip if exceeded max retries
            if num_attempts >= max_retries:
                logger.debug(
                    f"Skipping invoice {inv.get('invoice_number')} - reached max retries ({num_attempts})"
                )
                continue

            # Determine exponential backoff delay (seconds) based on attempts so far
            # Use: delay = base * (2 ** (num_attempts - 1)) where if num_attempts==0 use 1
            base = cfg_backoff
            # Next attempt number is num_attempts + 1
            # Compute allowed_time = last_attempt_time + base * (2 ** (num_attempts))
            allowed = True
            if num_attempts > 0:
                last_attempt = attempts[-1].get("timestamp")
                # If timestamp stored as datetime, use directly; if string, attempt parse
                if isinstance(last_attempt, str):
                    try:
                        last_attempt = datetime.fromisoformat(last_attempt)
                    except Exception:
                        last_attempt = None
                if last_attempt:
                    delay_seconds = base * (2 ** (num_attempts - 1))
                    next_allowed_time = last_attempt + timedelta(seconds=delay_seconds)
                    if now < next_allowed_time:
                        allowed = False
                        logger.debug(
                            f"Invoice {inv.get('invoice_number')} next attempt at {next_allowed_time}"
                        )

            if not allowed:
                continue

            retried += 1
            res = await self._attempt_charge_invoice(inv, db)
            if res.get("success"):
                paid += 1
            else:
                failed += 1

        return {"retried": retried, "paid": paid, "failed": failed}
