import logging
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

import sentry_sdk
from pymongo import ReturnDocument

from business_operations.models.usage_models import (QuotaLimit, UsageRecord,
                                                     UsageType)

logger = logging.getLogger("business.operations.usage")


class UsageTrackingService:
    """Service for tracking usage and enforcing quotas"""

    def __init__(self, db_service: Optional[object] = None):
        self.unit_pricing = {
            UsageType.PAGE_PROCESSING: Decimal("0.10"),  # $0.10 per page
            UsageType.DOCUMENT_PROCESSING: Decimal("0.50"),  # $0.50 per document
            UsageType.API_CALL: Decimal("0.01"),  # $0.01 per API call
            UsageType.STORAGE: Decimal("0.02"),  # $0.02 per MB per month
        }
        # Optional injected DB service (used by tests / integration fakes). When provided,
        # methods will use this DB instead of the global get_database_service().database.
        self._injected_db_service = db_service

    async def _get_db(self):
        """Return an object exposing the DB collections.

        If a db_service was injected at construction, return it directly. Otherwise
        fall back to the application global DatabaseService provided by the
        dependencies bootstrap.
        """
        if self._injected_db_service is not None:
            return self._injected_db_service
        from ocr_engine.config.dependencies import get_database_service

        return get_database_service().database

    async def check_and_reserve(
        self,
        user_id: str,
        *args,
        usage_type: Optional[UsageType] = None,
        quantity: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Atomically check quota and reserve (increment) usage for a billing cycle.

        Returns a dict with keys: allowed (bool), limit (optional), current_usage (optional), error (optional)
        """
        try:
            # Normalize positional vs keyword arguments to support both calling conventions
            # - (user_id, UsageType, quantity)
            # - (user_id, quantity, usage_type='document')  (used by some tests)
            if args:
                # If usage_type not provided as kwarg, assume first positional may be usage_type
                if usage_type is None:
                    if len(args) >= 1:
                        usage_type = args[0]
                # If quantity not provided as kwarg, look for it in positional args
                if quantity is None:
                    if len(args) >= 2:
                        quantity = args[1]
                    elif len(args) == 1 and isinstance(args[0], (int, float)):
                        # Single positional numeric arg likely represents quantity in test calls
                        quantity = args[0]

            # Coerce usage_type from string to UsageType enum when needed
            if isinstance(usage_type, str):
                try:
                    # Match by name or value (case-insensitive)
                    found = None
                    for member in UsageType:
                        if (
                            member.name.lower() == usage_type.lower()
                            or str(member.value).lower() == usage_type.lower()
                        ):
                            found = member
                            break
                    if found is not None:
                        usage_type = found
                    else:
                        # Last resort: try map common names
                        mapping = {
                            "document": UsageType.DOCUMENT_PROCESSING,
                            "documents": UsageType.DOCUMENT_PROCESSING,
                            "page": UsageType.PAGE_PROCESSING,
                            "page_processing": UsageType.PAGE_PROCESSING,
                            "api": UsageType.API_CALL,
                            "api_call": UsageType.API_CALL,
                            "storage": UsageType.STORAGE,
                        }
                        usage_type = mapping.get(usage_type.lower(), usage_type)
                except Exception:
                    pass

            # Ensure quantity has a numeric default
            if quantity is None:
                quantity = 0.0

            db = await self._get_db()

            billing_cycle = self._get_current_billing_cycle()
            query = {
                "user_id": user_id,
                "usage_type": usage_type,
                "billing_cycle": billing_cycle,
            }

            # Normalize quantity
            try:
                quantity = float(quantity)
            except Exception:
                quantity = 0.0

            # Read subscription early so we can include its values in the upsert atomically.
            subscription = await db.subscriptions.find_one({"user_id": user_id})

            # If no subscription found, briefly retry a few times to reduce race window
            # where a concurrent subscription upsert is in progress (tests simulate this).
            if subscription is None:
                try:
                    import asyncio as _asyncio

                    # increase retries to reduce race window when subscription is being upserted
                    # (short-term mitigation). We keep sleeps small to avoid long blocking in fast tests.
                    for _attempt in range(50):
                        await _asyncio.sleep(0.02)
                        subscription = await db.subscriptions.find_one(
                            {"user_id": user_id}
                        )
                        if subscription is not None:
                            break
                except Exception:
                    # If something goes wrong while retrying, continue with subscription=None
                    sentry_sdk.capture_exception()
                    subscription = None

            # If still no subscription after retries, be conservative and deny the reservation
            # to prevent potential over-allocation while a subscription upsert is in-flight.
            if subscription is None:
                logger.warning(
                    f"Subscription for user {user_id} not found after retries; denying reservation to avoid over-allocation"
                )
                return {"allowed": False, "limit": 0}

            # Derive limit and is_hard from subscription (if any)
            limit_value = None
            is_hard = True
            if subscription:
                if usage_type == UsageType.DOCUMENT_PROCESSING:
                    limit_value = subscription.get("monthly_quota_documents")
                elif usage_type == UsageType.API_CALL:
                    limit_value = subscription.get("monthly_api_credits")
                else:
                    limit_value = None
                is_hard = subscription.get("is_hard_limit", True)

                # Quick denial: if single quantity exceeds a hard subscription limit
                if (
                    limit_value is not None
                    and is_hard
                    and quantity > float(limit_value)
                ):
                    return {"allowed": False, "limit": limit_value}

            # Build set_on_insert doc
            set_on_insert = {
                "reset_date": datetime.now(timezone.utc) + timedelta(days=30),
                "is_hard_limit": is_hard,
            }
            if limit_value is not None:
                set_on_insert["limit_value"] = float(limit_value)
            else:
                set_on_insert["limit_value"] = None

            # --- NEW: Pre-check that a quota_limits document exists (with short retries).
            # If the quota_limits doc is missing while subscription exists, we conservatively
            # deny reservations until the quota record is seeded by the subscription updater.
            try:
                import asyncio as _asyncio

                quota_exists = await db.quota_limits.find_one(query)
                if quota_exists is None:
                    # short retry loop for quota document appearance
                    for _q_attempt in range(50):
                        await _asyncio.sleep(0.02)
                        quota_exists = await db.quota_limits.find_one(query)
                        if quota_exists is not None:
                            break
                if quota_exists is None:
                    logger.warning(
                        f"Quota limits for user {user_id} not present yet; denying reservation to avoid over-allocation"
                    )
                    return {"allowed": False, "limit": limit_value}
            except Exception as e:
                # If anything goes wrong checking quota existence, conservatively deny
                sentry_sdk.capture_exception(e)
                logger.warning(
                    f"Error while checking quota_limits existence for user {user_id}; denying reservation"
                )
                return {"allowed": False, "limit": limit_value}

            # --- Robust atomic path: try conditional update_one first, then fallback to safe create+conditional update by _id ---
            try:
                # Ensure a unique index on (user_id, usage_type, billing_cycle) is best-effort
                try:
                    await db.quota_limits.create_index(
                        [("user_id", 1), ("usage_type", 1), ("billing_cycle", 1)],
                        unique=True,
                    )
                except Exception:
                    pass

                from pymongo.errors import DuplicateKeyError

                max_attempts = 5

                # If the underlying driver exposes a client and supports sessions/transactions,
                # prefer a transactionally-seeded + conditional increment path to avoid race windows
                # where a concurrent subscription upsert may be seeding quota_limits.
                client = getattr(db, "client", None)
                if client is not None:
                    # Attempt to obtain a session context in a way that supports both
                    # Motor (async) and sync/patched clients used in tests.
                    try:
                        session_ctx = None
                        start_fn = getattr(client, "start_session", None)
                        if start_fn is not None:
                            raw = start_fn()
                            import inspect as _inspect

                            if _inspect.isawaitable(raw):
                                try:
                                    session_ctx = await raw
                                except Exception:
                                    session_ctx = None
                            else:
                                session_ctx = raw

                        # If we received an async context manager, use it; otherwise skip transactional path
                        if session_ctx is not None and hasattr(
                            session_ctx, "__aenter__"
                        ):
                            try:
                                async with session_ctx as session:
                                    try:
                                        async with session.start_transaction():
                                            # Within a transaction: ensure quota_limits exists and perform conditional increment
                                            quota_doc = await db.quota_limits.find_one(
                                                query, session=session
                                            )
                                            if quota_doc is None:
                                                seed_doc = {
                                                    "user_id": query.get("user_id"),
                                                    "usage_type": query.get(
                                                        "usage_type"
                                                    ),
                                                    "billing_cycle": query.get(
                                                        "billing_cycle"
                                                    ),
                                                    "limit_value": float(limit_value)
                                                    if limit_value is not None
                                                    else None,
                                                    "is_hard_limit": is_hard,
                                                    "current_usage": 0,
                                                    "reset_date": set_on_insert[
                                                        "reset_date"
                                                    ],
                                                }
                                                await db.quota_limits.insert_one(
                                                    seed_doc, session=session
                                                )
                                                quota_doc = seed_doc

                                            conditional_filter = {
                                                **query,
                                                "$or": [
                                                    {"limit_value": None},
                                                    {"is_hard_limit": False},
                                                    {
                                                        "current_usage": {
                                                            "$lte": (
                                                                quota_doc.get(
                                                                    "limit_value"
                                                                )
                                                                if quota_doc.get(
                                                                    "limit_value"
                                                                )
                                                                is not None
                                                                else float("inf")
                                                            )
                                                            - quantity
                                                        }
                                                    },
                                                ],
                                            }

                                            res = await db.quota_limits.update_one(
                                                conditional_filter,
                                                {"$inc": {"current_usage": quantity}},
                                                session=session,
                                            )
                                            if getattr(res, "matched_count", 0) == 1:
                                                after = await db.quota_limits.find_one(
                                                    query, session=session
                                                )
                                                return {
                                                    "allowed": True,
                                                    "limit": after.get("limit_value"),
                                                    "current_usage": after.get(
                                                        "current_usage"
                                                    ),
                                                }

                                            after = await db.quota_limits.find_one(
                                                query, session=session
                                            )
                                            return {
                                                "allowed": False,
                                                "limit": after.get("limit_value"),
                                                "current_usage": after.get(
                                                    "current_usage"
                                                ),
                                            }
                                    except Exception:
                                        # Transaction failed; fall through to non-transactional path
                                        pass
                            except Exception:
                                # Session context cannot be used as async context manager; continue
                                pass
                        # else: no usable session_ctx; continue to non-transactional path
                    except Exception:
                        # Any unexpected error obtaining/using session should not block fallback path
                        pass

                for attempt in range(max_attempts):
                    try:
                        # Conditional filter to allow increment only when there's capacity
                        conditional_filter = {
                            **query,
                            "$or": [
                                {"limit_value": None},
                                {"is_hard_limit": False},
                                {
                                    "current_usage": {
                                        "$lte": (
                                            limit_value
                                            if limit_value is not None
                                            else float("inf")
                                        )
                                        - quantity
                                    }
                                },
                            ],
                        }

                        # Try to atomically increment existing quota doc using update_one (respects conditional filter in FakeDB)
                        try:
                            res = await db.quota_limits.update_one(
                                conditional_filter,
                                {"$inc": {"current_usage": quantity}},
                                upsert=False,
                            )
                        except Exception:
                            res = None

                        if res is not None and getattr(res, "matched_count", 0) == 1:
                            after = await db.quota_limits.find_one(query)
                            return {
                                "allowed": True,
                                "limit": after.get("limit_value"),
                                "current_usage": after.get("current_usage"),
                            }

                        # Fallback: try find_one_and_update without upsert (some drivers support this atomically)
                        try:
                            updated = await db.quota_limits.find_one_and_update(
                                conditional_filter,
                                {"$inc": {"current_usage": quantity}},
                                return_document=ReturnDocument.AFTER,
                                upsert=False,
                            )
                        except Exception:
                            updated = None

                        if updated is not None:
                            return {
                                "allowed": True,
                                "limit": updated.get("limit_value"),
                                "current_usage": updated.get("current_usage"),
                            }

                        # No existing doc matched capacity. Attempt safe creation then conditional increment by _id.
                        base_filter = {**query}
                        set_on_insert_doc = {
                            "user_id": query.get("user_id"),
                            "usage_type": query.get("usage_type"),
                            "billing_cycle": query.get("billing_cycle"),
                            "limit_value": float(limit_value)
                            if limit_value is not None
                            else None,
                            "is_hard_limit": is_hard,
                            "current_usage": 0,
                            "reset_date": set_on_insert["reset_date"],
                        }

                        try:
                            created = await db.quota_limits.find_one_and_update(
                                base_filter,
                                {"$setOnInsert": set_on_insert_doc},
                                upsert=True,
                                return_document=ReturnDocument.AFTER,
                            )
                        except Exception:
                            created = None

                        if created is not None and created.get("_id") is not None:
                            try:
                                incr_res = await db.quota_limits.update_one(
                                    {
                                        "_id": created.get("_id"),
                                        "current_usage": {
                                            "$lte": (
                                                created.get("limit_value")
                                                if created.get("limit_value")
                                                is not None
                                                else float("inf")
                                            )
                                            - quantity
                                        },
                                    },
                                    {"$inc": {"current_usage": quantity}},
                                )
                            except Exception:
                                incr_res = None

                            if (
                                incr_res is not None
                                and getattr(incr_res, "matched_count", 0) == 1
                            ):
                                after = await db.quota_limits.find_one(query)
                                return {
                                    "allowed": True,
                                    "limit": after.get("limit_value"),
                                    "current_usage": after.get("current_usage"),
                                }

                            # Could not increment due to capacity
                            after = await db.quota_limits.find_one(query)
                            return {
                                "allowed": False,
                                "limit": after.get("limit_value"),
                                "current_usage": after.get("current_usage"),
                            }

                    except Exception as e:
                        sentry_sdk.capture_exception(e)
                        logger.warning(
                            f"Transient DB write error on atomic check_and_reserve attempt {attempt + 1}: {e}"
                        )
                        # Be conservative on DB errors: deny to avoid over-allocation
                        return {"allowed": False, "error": str(e)}

                # If we've exhausted attempts, fetch existing and make conservative decision
                existing = await db.quota_limits.find_one(query)
                if existing:
                    projected = existing.get("current_usage", 0) + quantity
                    if (
                        existing.get("is_hard_limit", True)
                        and existing.get("limit_value") is not None
                        and projected > existing.get("limit_value")
                    ):
                        return {
                            "allowed": False,
                            "limit": existing.get("limit_value"),
                            "current_usage": existing.get("current_usage", 0),
                        }
                    return {
                        "allowed": True,
                        "limit": existing.get("limit_value"),
                        "current_usage": existing.get("current_usage", 0),
                    }

                return {"allowed": False, "limit": limit_value}

            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.warning(
                    f"Transient DB write error on atomic check_and_reserve: {e}"
                )
                return {"allowed": False, "error": str(e)}

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Quota check_and_reserve failed: {e}")
            # Fail closed by default to avoid over-allocation
            return {"allowed": False, "error": str(e)}

    async def track_usage(
        self,
        user_id: str,
        usage_type: UsageType,
        quantity: float,
        resource_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[UsageRecord]:
        """Track usage and check quota limits"""
        try:
            logger.info(
                f"track_usage entry: user_id={user_id}, usage_type={usage_type}, quantity={quantity}, resource_id={resource_id}"
            )
            db = await self._get_db()

            # Lookup user flexibly: tests may store user _id as ObjectId while callers pass string ids.
            user = await db.users.find_one({"_id": user_id})
            if not user:
                # Try interpreting user_id as an ObjectId string when possible
                try:
                    from bson import ObjectId

                    if isinstance(user_id, str) and len(user_id) == 24:
                        user = await db.users.find_one({"_id": ObjectId(user_id)})
                        if user:
                            logger.debug(
                                f"Resolved user_id string to ObjectId for user {user_id}"
                            )
                except Exception:
                    # ignore bson import/parse errors and continue
                    user = None

            if not user:
                logger.error(f"User {user_id} not found for usage tracking")
                return None

            # Atomically check and reserve quota
            quota_result = await self.check_and_reserve(user_id, usage_type, quantity)
            if not quota_result.get("allowed", True):
                logger.warning(
                    f"Quota exceeded for user {user_id}, usage_type {usage_type}"
                )
                metadata = metadata or {}
                metadata["quota_exceeded"] = True
                metadata["quota_limit"] = quota_result.get("limit")

            # Calculate costs
            unit_cost = float(self.unit_pricing[usage_type])
            total_cost = unit_cost * quantity

            # Get current billing cycle
            billing_cycle = self._get_current_billing_cycle()

            # Create usage record
            usage_record = UsageRecord(
                user_id=user_id,
                usage_type=usage_type,
                quantity=quantity,
                unit_cost=unit_cost,
                total_cost=total_cost,
                resource_id=resource_id,
                metadata=metadata or {},
                billing_cycle=billing_cycle,
            )

            # Save to database

            # Attempt insert and log concise debug info
            try:
                res = await db.usage_records.insert_one(
                    usage_record.model_dump(by_alias=True)
                )
                inserted = getattr(res, "inserted_id", None)
                coll_name = getattr(db.usage_records, "name", None)
                db_name = getattr(
                    getattr(db.usage_records, "database", None), "name", None
                )
                logger.info(
                    f"usage_records.insert_one -> inserted_id={inserted}, db={db_name}, coll={coll_name}"
                )
            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.error(f"Failed to insert usage_record for user {user_id}: {e}")
                raise

            logger.info(
                f"Usage tracked: {usage_type} for user {user_id}, quantity {quantity}",
                extra={
                    "user_id": user_id,
                    "usage_type": usage_type.value,
                    "quantity": quantity,
                    "total_cost": total_cost,
                    "action": "usage_tracked",
                },
            )

            return usage_record

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(
                f"Failed to track usage: {e}",
                extra={
                    "user_id": user_id,
                    "usage_type": getattr(usage_type, "value", usage_type),
                    "quantity": quantity,
                    "action": "usage_tracking_error",
                    "error": str(e),
                },
            )
            return None

    async def _check_quota(
        self, user_id: str, usage_type: UsageType, quantity: float
    ) -> Dict[str, Any]:
        """Check if usage would exceed quota limits"""
        try:
            db = await self._get_db()

            billing_cycle = self._get_current_billing_cycle()

            # Find applicable quota limit
            query = {
                "user_id": user_id,
                "usage_type": usage_type,
                "billing_cycle": billing_cycle,
            }

            quota = await db.quota_limits.find_one(query)

            if not quota:
                # No quota defined - unlimited usage
                return {"allowed": True, "limit": None}

            quota_obj = QuotaLimit(**quota)
            projected_usage = quota_obj.current_usage + quantity

            if projected_usage > quota_obj.limit_value:
                return {
                    "allowed": not quota_obj.is_hard_limit,
                    "limit": quota_obj.limit_value,
                    "current_usage": quota_obj.current_usage,
                    "projected_usage": projected_usage,
                }

            return {"allowed": True, "limit": quota_obj.limit_value}

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Quota check failed: {e}")
            # Fail open - allow usage if quota check fails
            return {"allowed": True, "error": str(e)}

    async def _update_quota_usage(
        self, user_id: str, usage_type: UsageType, quantity: float
    ):
        """Update current usage in quota limits"""
        try:
            db = await self._get_db()

            billing_cycle = self._get_current_billing_cycle()

            query = {
                "user_id": user_id,
                "usage_type": usage_type,
                "billing_cycle": billing_cycle,
            }

            await db.quota_limits.update_one(
                query,
                {"$inc": {"current_usage": quantity}},
                upsert=True,  # Create quota record if it doesn't exist
            )

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to update quota usage: {e}")

    async def get_user_usage_summary(
        self, user_id: str, billing_cycle: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get usage summary for a user"""
        try:
            db = await self._get_db()

            if not billing_cycle:
                billing_cycle = self._get_current_billing_cycle()

            # Aggregate usage by type
            pipeline = [
                {"$match": {"user_id": user_id, "billing_cycle": billing_cycle}},
                {
                    "$group": {
                        "_id": "$usage_type",
                        "total_quantity": {"$sum": "$quantity"},
                        "total_cost": {"$sum": "$total_cost"},
                        "record_count": {"$sum": 1},
                    }
                },
            ]

            cursor = await db.usage_records.aggregate(pipeline)
            usage_by_type = await cursor.to_list(length=None)

            # Get quota limits
            quotas = await db.quota_limits.find(
                {"user_id": user_id, "billing_cycle": billing_cycle}
            ).to_list(length=None)

            # Calculate totals
            total_cost = sum(item["total_cost"] for item in usage_by_type)
            total_quantity = sum(item["total_quantity"] for item in usage_by_type)

            return {
                "billing_cycle": billing_cycle,
                "usage_by_type": {item["_id"]: item for item in usage_by_type},
                "quota_limits": quotas,
                "totals": {"quantity": total_quantity, "cost": total_cost},
            }

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.error(f"Failed to get user usage summary: {e}")
            return {}

    def _get_current_billing_cycle(self) -> str:
        """Get current billing cycle in YYYY-MM format"""
        now = datetime.now(timezone.utc)
        return now.strftime("%Y-%m")

    async def record_api_call(
        self, user_id: str, route: str = None, metadata: Optional[Dict[str, Any]] = None
    ) -> Optional[UsageRecord]:
        """High-level helper to reserve an API call and record the usage.

        This method will consult SubscriptionService.check_and_reserve_api_calls to atomically reserve
        API credits for the current billing cycle. Behavior depends on quota policy:
        - If reserved: record usage normally (counts against quota).
        - If not allowed and API_POLICY allows overage, record usage and mark as overage (SubscriptionService.record_overage will be used).
        - If not allowed and API_POLICY enforces hard limits, return None (caller should respond with 429).
        """
        try:
            from business_operations.services.subscription_service import \
                SubscriptionService

            sub_svc = SubscriptionService()
            reserve = await sub_svc.check_and_reserve_api_calls(user_id, calls=1)

            # If allowed, record usage normally
            if reserve.get("allowed"):
                return await self.track_usage(
                    user_id, UsageType.API_CALL, 1, resource_id=None, metadata=metadata
                )

            # Not allowed: decide policy (allow_overage or hard_limit)
            # Default API overage policy is 'allow_overage' (record as overage and continue)
            # Prefer explicit env override for tests/runtime overrides, fall back to centralized config
            import os

            env_policy = os.getenv("API_OVERAGE_POLICY")
            if env_policy:
                api_policy = env_policy.lower()
            else:
                from ocr_engine.config.factory import get_config

                api_policy = (
                    get_config().billing.api_overage_policy or "allow_overage"
                ).lower()
            if api_policy in ("allow_overage", "allow"):
                # record overage and continue
                # compute defaults and delegate to subscription service
                await self.record_overage(user_id, 1, UsageType.API_CALL)
                return {"allowed": True, "overage": True}
            else:
                # Hard limits: do not record usage, signal caller to respond with 429
                return None

        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.exception(f"Failed to record API call for user {user_id}: {e}")
            return None

    async def _record_overage(self, user_id: str, units: float, usage_type) -> None:
        """Internal helper to record an overage event by delegating to SubscriptionService.record_overage.

        This computes the billing cycle and amount (based on unit_pricing) and calls
        SubscriptionService.record_overage with the canonical signature.
        """
        try:
            # Normalize usage_type to UsageType enum if provided as string
            if isinstance(usage_type, str):
                try:
                    for member in UsageType:
                        if (
                            member.name.lower() == usage_type.lower()
                            or str(member.value).lower() == usage_type.lower()
                        ):
                            usage_type = member
                            break
                except Exception:
                    pass

            # Ensure we have a UsageType
            if not isinstance(usage_type, UsageType):
                # fallback to API_CALL if unknown
                usage_type = UsageType.API_CALL

            billing_cycle = self._get_current_billing_cycle()
            unit_cost = float(self.unit_pricing.get(usage_type, Decimal("0")))
            amount = unit_cost * float(units)

            # Delegate to SubscriptionService.record_overage
            try:
                from business_operations.services.subscription_service import \
                    SubscriptionService

                svc = SubscriptionService()
                # subscription_service.record_overage signature: (user_id, billing_cycle, units, amount, usage_type, usage_record_id=None)
                await svc.record_overage(
                    user_id, billing_cycle, units, amount, usage_type
                )
            except Exception as e:
                sentry_sdk.capture_exception(e)
                logger.warning(
                    f"Failed to delegate overage to SubscriptionService for user {user_id}: {e}"
                )
        except Exception as e:
            sentry_sdk.capture_exception(e)
            logger.warning(
                f"Failed to record overage in UsageTrackingService for user {user_id}: {e}"
            )

    async def record_overage(self, user_id: str, units: float, usage_type) -> None:
        """Public API used by middleware to record overage. Calls internal helper.

        Kept separate to match existing call-sites and provide a clear public contract.
        """
        await self._record_overage(user_id, units, usage_type)
