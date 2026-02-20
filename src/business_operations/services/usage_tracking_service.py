import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
from decimal import Decimal
import os


from business_operations.models.usage_models import UsageRecord, UsageType, QuotaLimit
from pymongo import ReturnDocument

logger = logging.getLogger("business.operations.usage")


class UsageTrackingService:
    """Service for tracking usage and enforcing quotas"""

    def __init__(self):
        self.unit_pricing = {
            UsageType.PAGE_PROCESSING: Decimal('0.10'),  # $0.10 per page
            UsageType.DOCUMENT_PROCESSING: Decimal('0.50'),  # $0.50 per document
            UsageType.API_CALL: Decimal('0.01'),  # $0.01 per API call
            UsageType.STORAGE: Decimal('0.02'),  # $0.02 per MB per month
        }

    async def check_and_reserve(self, user_id: str, usage_type: UsageType, quantity: float) -> Dict[str, Any]:
        """Atomically check quota and reserve (increment) usage for a billing cycle.

        Returns a dict with keys: allowed (bool), limit (optional), current_usage (optional), error (optional)
        """
        try:
            from ocr_engine.config.dependencies import get_database_service
            db = get_database_service().database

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
                if limit_value is not None and is_hard and quantity > float(limit_value):
                    return {"allowed": False, "limit": limit_value}

            # Build filter allowing increment when within limits or when soft/unlimited
            atomic_filter = {
                **query,
                "$or": [
                    {"$expr": {"$lte": [{"$add": ["$current_usage", quantity]}, "$limit_value"]}},
                    {"is_hard_limit": False},
                    {"limit_value": None},
                ],
            }

            # Build upsert update with subscription-derived values (or permissive defaults)
            set_on_insert = {
                "reset_date": datetime.now(timezone.utc) + timedelta(days=30),
                "is_hard_limit": is_hard,
            }
            if limit_value is not None:
                set_on_insert["limit_value"] = float(limit_value)
            else:
                set_on_insert["limit_value"] = None

            upsert_update = {
                "$inc": {"current_usage": quantity},
                "$setOnInsert": set_on_insert,
            }

            # Attempt single atomic update+increment. Prefer find_one_and_update when available (tests use FakeCollection)
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    # If the collection supports find_one_and_update (synchronous or async), prefer it for an atomic read-modify-return.
                    if hasattr(db.quota_limits, 'find_one_and_update'):
                        try:
                            result = await db.quota_limits.find_one_and_update(
                                atomic_filter,
                                upsert_update,
                                return_document=ReturnDocument.AFTER,
                                upsert=True,
                            )
                        except TypeError:
                            # Some fake implementations may not accept named args exactly; try positional fallback
                            result = await db.quota_limits.find_one_and_update(atomic_filter, upsert_update, ReturnDocument.AFTER, True)

                        if result:
                            return {
                                "allowed": True,
                                "limit": result.get("limit_value"),
                                "current_usage": result.get("current_usage"),
                            }

                        # If find_one_and_update returned None, it means the atomic_filter didn't match (e.g. would exceed hard limit)
                        # Re-fetch existing quota doc and decide conservatively: deny for hard limits, allow for soft/unlimited.
                        existing = await db.quota_limits.find_one(query)
                        if existing:
                            limit_val = existing.get("limit_value")
                            is_hard_existing = existing.get("is_hard_limit", True)
                            projected = existing.get("current_usage", 0) + quantity
                            if is_hard_existing and limit_val is not None and projected > limit_val:
                                return {"allowed": False, "limit": limit_val, "current_usage": existing.get("current_usage", 0)}
                            # Soft limit or unlimited -> allow but report current usage
                            return {"allowed": True, "limit": limit_val, "current_usage": existing.get("current_usage", 0)}

                        # No existing doc found after atomic attempt -> retry (likely a race / duplicate key occurred)
                        if attempt < max_retries - 1:
                            await __import__('asyncio').sleep(0.02 * (attempt + 1))
                            continue
                        # As last resort, be conservative and deny when subscription is hard-limited
                        if is_hard and limit_value is not None:
                            return {"allowed": False, "limit": limit_value}
                        return {"allowed": True, "limit": limit_value, "current_usage": 0}

                    # Fallback to update_one/upsert path for real drivers
                    update_result = await db.quota_limits.update_one(
                        atomic_filter,
                        upsert_update,
                        upsert=True,
                    )

                    # If the update either upserted a new doc or modified/matched an existing one, fetch the resulting doc.
                    if getattr(update_result, "upserted_id", None) is not None or getattr(update_result, "modified_count", 0) > 0 or getattr(update_result, "matched_count", 0) > 0:
                        # fetch latest
                        result = await db.quota_limits.find_one(query)
                        if result:
                            return {
                                "allowed": True,
                                "limit": result.get("limit_value"),
                                "current_usage": result.get("current_usage"),
                            }

                    # If update did not apply (no match), re-check existing doc and decide conservatively
                    existing = await db.quota_limits.find_one(query)
                    if existing:
                        limit_val = existing.get("limit_value")
                        is_hard_existing = existing.get("is_hard_limit", True)
                        projected = existing.get("current_usage", 0) + quantity
                        if is_hard_existing and limit_val is not None and projected > limit_val:
                            return {"allowed": False, "limit": limit_val, "current_usage": existing.get("current_usage", 0)}
                        return {"allowed": True, "limit": limit_val, "current_usage": existing.get("current_usage", 0)}

                    # If update did not apply and no existing doc, possibly a race; retry a few times
                    if attempt < max_retries - 1:
                        await __import__('asyncio').sleep(0.02 * (attempt + 1))
                        continue

                    # As a last resort, allow if not hard-limited
                    if is_hard and limit_value is not None:
                        return {"allowed": False, "limit": limit_value}
                    return {"allowed": True, "limit": limit_value, "current_usage": 0}

                except Exception as e:
                    # If it's likely a duplicate key or transient write error, retry a few times before failing over
                    logger.warning(f"Transient DB write error on check_and_reserve attempt {attempt+1}: {e}")
                    if attempt < max_retries - 1:
                        await __import__('asyncio').sleep(0.02 * (attempt + 1))
                        continue
                    # fall through to existing fallback logic
                    break

            # If we didn't get a result, re-check the existing document to determine outcome.
            existing = await db.quota_limits.find_one(query)
            if existing:
                limit_val = existing.get("limit_value")
                is_hard_existing = existing.get("is_hard_limit", True)
                projected = existing.get("current_usage", 0) + quantity
                if is_hard_existing and limit_val is not None and projected > limit_val:
                    return {"allowed": False, "limit": limit_val, "current_usage": existing.get("current_usage", 0)}
                return {
                    "allowed": True,
                    "limit": limit_val,
                    "current_usage": existing.get("current_usage", 0),
                }

            # As a last resort (shouldn't usually happen), treat as permissive and allow usage
            return {"allowed": True, "limit": None, "current_usage": quantity}

        except Exception as e:
            logger.error(f"Quota check_and_reserve failed: {e}")
            # Fail open for reliability
            return {"allowed": True, "error": str(e)}

    async def track_usage(self,
                          user_id: str,
                          usage_type: UsageType,
                          quantity: float,
                          resource_id: Optional[str] = None,
                          metadata: Optional[Dict[str, Any]] = None) -> Optional[UsageRecord]:
        """Track usage and check quota limits"""
        try:
            from ocr_engine.config.dependencies import get_database_service
            db = get_database_service().database


            user = await db.users.find_one({"_id": user_id})
            if not user:
                logger.error(f"User {user_id} not found for usage tracking")
                return None

            # Atomically check and reserve quota
            quota_result = await self.check_and_reserve(user_id, usage_type, quantity)
            if not quota_result.get("allowed", True):
                logger.warning(f"Quota exceeded for user {user_id}, usage_type {usage_type}")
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
                billing_cycle=billing_cycle
            )

            # Save to database
            result = await db.usage_records.insert_one(usage_record.model_dump(by_alias=True))

            logger.info(f"Usage tracked: {usage_type} for user {user_id}, quantity {quantity}", extra={
                "user_id": user_id,
                "usage_type": usage_type.value,
                "quantity": quantity,
                "total_cost": total_cost,
                "action": "usage_tracked"
            })

            return usage_record

        except Exception as e:
            logger.error(f"Failed to track usage: {e}", extra={
                "user_id": user_id,
                "usage_type": getattr(usage_type, "value", usage_type),
                "quantity": quantity,
                "action": "usage_tracking_error",
                "error": str(e)
            })
            return None

    async def _check_quota(self, user_id: str, usage_type: UsageType, quantity: float) -> \
    Dict[str, Any]:
        """Check if usage would exceed quota limits"""
        try:
            from ocr_engine.config.dependencies import get_database_service
            db = get_database_service().database

            billing_cycle = self._get_current_billing_cycle()

            # Find applicable quota limit
            query = {
                "user_id": user_id,
                "usage_type": usage_type,
                "billing_cycle": billing_cycle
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
                    "projected_usage": projected_usage
                }

            return {"allowed": True, "limit": quota_obj.limit_value}

        except Exception as e:
            logger.error(f"Quota check failed: {e}")
            # Fail open - allow usage if quota check fails
            return {"allowed": True, "error": str(e)}

    async def _update_quota_usage(self, user_id: str, usage_type: UsageType, quantity: float):
        """Update current usage in quota limits"""
        try:
            from ocr_engine.config.dependencies import get_database_service
            db = get_database_service().database

            billing_cycle = self._get_current_billing_cycle()

            query = {
                "user_id": user_id,
                "usage_type": usage_type,
                "billing_cycle": billing_cycle
            }

            await db.quota_limits.update_one(
                query,
                {"$inc": {"current_usage": quantity}},
                upsert=True  # Create quota record if it doesn't exist
            )

        except Exception as e:
            logger.error(f"Failed to update quota usage: {e}")

    async def get_user_usage_summary(self, user_id: str, billing_cycle: Optional[str] = None) -> Dict[str, Any]:
        """Get usage summary for a user"""
        try:
            from ocr_engine.config.dependencies import get_database_service
            db = get_database_service().database

            if not billing_cycle:
                billing_cycle = self._get_current_billing_cycle()

            # Aggregate usage by type
            pipeline = [
                {"$match": {"user_id": user_id, "billing_cycle": billing_cycle}},
                {"$group": {
                    "_id": "$usage_type",
                    "total_quantity": {"$sum": "$quantity"},
                    "total_cost": {"$sum": "$total_cost"},
                    "record_count": {"$sum": 1}
                }}
            ]

            cursor = await db.usage_records.aggregate(pipeline)
            usage_by_type = await cursor.to_list(length=None)

            # Get quota limits
            quotas = await db.quota_limits.find({
                "user_id": user_id,
                "billing_cycle": billing_cycle
            }).to_list(length=None)

            # Calculate totals
            total_cost = sum(item["total_cost"] for item in usage_by_type)
            total_quantity = sum(item["total_quantity"] for item in usage_by_type)

            return {
                "billing_cycle": billing_cycle,
                "usage_by_type": {item["_id"]: item for item in usage_by_type},
                "quota_limits": quotas,
                "totals": {
                    "quantity": total_quantity,
                    "cost": total_cost
            }
            }

        except Exception as e:
            logger.error(f"Failed to get user usage summary: {e}")
            return {}

    def _get_current_billing_cycle(self) -> str:
        """Get current billing cycle in YYYY-MM format"""
        now = datetime.now(timezone.utc)
        return now.strftime("%Y-%m")

    async def record_api_call(self, user_id: str, route: str = None, metadata: Optional[Dict[str, Any]] = None) -> Optional[UsageRecord]:
        """High-level helper to reserve an API call and record the usage.

        This method will consult SubscriptionService.check_and_reserve_api_calls to atomically reserve
        API credits for the current billing cycle. Behavior depends on quota policy:
        - If reserved: record usage normally (counts against quota).
        - If not allowed and API_POLICY allows overage, record usage and mark as overage (SubscriptionService.record_overage will be used).
        - If not allowed and API_POLICY enforces hard limits, return None (caller should respond with 429).
        """
        try:
            from business_operations.services.subscription_service import SubscriptionService

            sub_svc = SubscriptionService()
            reserve = await sub_svc.check_and_reserve_api_calls(user_id, calls=1)

            # If allowed, record usage normally
            if reserve.get('allowed'):
                return await self.track_usage(user_id, UsageType.API_CALL, 1, resource_id=None, metadata=metadata)

            # Not allowed: decide policy (allow_overage or hard_limit)
            api_policy = (os.getenv('API_OVERAGE_POLICY') or '').lower()  # 'allow_overage' or 'hard_limit'
            if api_policy in ('allow_overage', 'allow'):
                # Record usage as overage and add pending_overage on subscription
                usage = await self.track_usage(user_id, UsageType.API_CALL, 1, resource_id=None, metadata=metadata)
                if usage:
                    # Record overage via subscription service
                    price_per_call = float(self.unit_pricing.get(UsageType.API_CALL, 0.0))
                    billing_cycle = self._get_current_billing_cycle()
                    try:
                        await sub_svc.record_overage(user_id, billing_cycle, units=1, amount=price_per_call, usage_type=UsageType.API_CALL, usage_record_id=str(usage.id))
                    except Exception:
                        logger.warning("Failed to record overage via subscription service")
                return usage

            # Hard limit: deny (return None so caller can 429)
            return None

        except Exception as e:
            logger.exception(f"Failed to record API call for user {user_id}: {e}")
            return None

    async def _derive_quota_from_subscription(self, subscription, usage_type: UsageType):
        """Derive quota limit values from a subscription object for a given usage type."""
        # Map subscription fields to usage types explicitly
        if hasattr(subscription, "monthly_quota_documents") and usage_type == UsageType.DOCUMENT_PROCESSING:
            return subscription.monthly_quota_documents
        elif hasattr(subscription, "monthly_api_credits") and usage_type == UsageType.API_CALL:
            return subscription.monthly_api_credits
        else:
            # fallback
            return None
