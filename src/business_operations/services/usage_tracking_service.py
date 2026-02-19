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

            # Try to atomically increment when within limits, or when quota is soft (is_hard_limit=False)
            atomic_filter = {
                **query,
                "$or": [
                    {"$expr": {"$lte": [{"$add": ["$current_usage", quantity]}, "$limit_value"]}},
                    {"is_hard_limit": False},
                    {"limit_value": None},
                ],
            }

            # We'll attempt to increment; if document doesn't exist we'll handle creation/fallback below
            update = {
                "$inc": {"current_usage": quantity},
                "$setOnInsert": {
                    # placeholder values - will be filled from subscription fallback if needed
                    "reset_date": datetime.now(timezone.utc) + timedelta(days=30),
                },
            }

            result = await db.quota_limits.find_one_and_update(
                atomic_filter,
                update,
                return_document=ReturnDocument.AFTER,
            )

            if result:
                # Successfully incremented under allowed conditions
                return {
                    "allowed": True,
                    "limit": result.get("limit_value"),
                    "current_usage": result.get("current_usage"),
                }

            # No document matched the atomic filter. Check if a quota doc exists at all.
            existing = await db.quota_limits.find_one(query)
            if existing:
                # Quota exists but increment would have exceeded a hard limit
                limit_val = existing.get("limit_value")
                is_hard = existing.get("is_hard_limit", True)
                projected = existing.get("current_usage", 0) + quantity
                allowed = not is_hard
                return {
                    "allowed": allowed,
                    "limit": limit_val,
                    "current_usage": existing.get("current_usage", 0),
                }

            # No quota doc exists: fall back to subscription values (if present) and create a quota doc atomically
            subscription = await db.subscriptions.find_one({"user_id": user_id})

            if subscription:
                # Determine default limit based on usage type
                if hasattr(subscription, "monthly_quota_documents") and usage_type == UsageType.DOCUMENT_PROCESSING:
                    limit_value = subscription.get("monthly_quota_documents")
                elif hasattr(subscription, "monthly_api_credits") and usage_type == UsageType.API_CALL:
                    limit_value = subscription.get("monthly_api_credits")
                else:
                    limit_value = None

                is_hard = subscription.get("is_hard_limit", True)

                # If subscription limit exists and this increment would exceed a hard limit, deny
                if limit_value is not None and is_hard and quantity > limit_value:
                    return {"allowed": False, "limit": limit_value}

                # Perform an upsert that atomically creates the quota doc (if missing) and increments usage.
                # The filter enforces existing-doc checks when present; upsert=True ensures only one creator.
                upsert_filter = {
                    **query,
                    "$or": [
                        {"$expr": {"$lte": [{"$add": ["$current_usage", quantity]}, "$limit_value"]}},
                        {"is_hard_limit": False},
                        {"limit_value": None},
                    ],
                }

                upsert_update = {
                    "$inc": {"current_usage": quantity},
                    "$setOnInsert": {
                        "limit_value": limit_value,
                        "is_hard_limit": is_hard,
                        "reset_date": datetime.now(timezone.utc) + timedelta(days=30),
                    },
                }

                result = await db.quota_limits.find_one_and_update(
                    upsert_filter,
                    upsert_update,
                    upsert=True,
                    return_document=ReturnDocument.AFTER,
                )

                if result:
                    return {"allowed": True, "limit": result.get("limit_value"), "current_usage": result.get("current_usage")}

                # If upsert returned nothing it means another concurrent operation prevented the increment (hard limit)
                existing = await db.quota_limits.find_one(query)
                if existing:
                    return {
                        "allowed": not existing.get("is_hard_limit", True),
                        "limit": existing.get("limit_value"),
                        "current_usage": existing.get("current_usage", 0),
                    }

                # As a last resort, deny if we couldn't create or increment safely
                return {"allowed": False, "limit": limit_value}

            # No subscription and no quota: treat as unlimited (fail-open) and create a permissive quota doc atomically
            permissive_update = {
                "$inc": {"current_usage": quantity},
                "$setOnInsert": {
                    "limit_value": None,
                    "current_usage": quantity,
                    "is_hard_limit": False,
                    "reset_date": datetime.now(timezone.utc) + timedelta(days=30),
                },
            }

            result = await db.quota_limits.find_one_and_update(
                {**query},
                permissive_update,
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )

            if result:
                return {"allowed": True, "limit": None, "current_usage": result.get("current_usage")}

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
        now = datetime.now()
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
