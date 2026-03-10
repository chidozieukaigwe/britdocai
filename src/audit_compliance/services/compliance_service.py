import logging
from datetime import datetime
from typing import Any, Dict, List

from ocr_engine.config.dependencies import get_database_service
from user_management.models.user_models import UserDB

logger = logging.getLogger(__name__)


class ComplianceService:
    @staticmethod
    async def export_user_data(user_id: str) -> Dict[str, Any]:
        """Export all user data for GDPR compliance"""

        try:
            db = get_database_service().database

            # Get user basic info
            user = await db.users.find_one({"_id": user_id})

            if not user:
                logger.info(f"COMPLIANCE_SERVICE: User {user_id} not found")
                return {}

            # Get user's documents
            documents = await db.documents.find({"user_id": user_id}).to_list(
                length=1000
            )

            # Get users audit logs
            audit_logs = await db.audit_logs.find({"user_id": user_id}).to_list(
                length=1000
            )

            return {
                "user_profile": user,
                "documents": documents,
                "activity_logs": audit_logs,
                "exported_at": datetime.now().isoformat(),
            }

        except Exception as e:
            logger.error(f"COMPLIANCE_SERVICE: Failed to export user data {e}")
            return {}

    @staticmethod
    async def delete_user_data(user_id: str) -> bool:
        """Delete all user data for GDPR right to be forgotten"""

        db = get_database_service().database

        try:
            # Soft delete user account
            await db.users.update_one(
                {"_id": user_id},
                {
                    "$set": {
                        "status": "deleted",
                        "email": f"deleted_{user_id}@example.com",  # Anonymize
                        "full_name": "Deleted User",
                        "deleted_at": datetime.now(),
                    }
                },
            )

            # Anonymize audit logs
            await db.audit_logs.update_many(
                {"user_id": user_id},
                {
                    "$set": {
                        "user_email": "deleted@example.com",
                        "user_role": None,
                        "ip_address": "0.0.0.0",
                    }
                },
            )

            # @todo Schedule hard deletion of documents (implement with Celery)
            await db.documents.update_many(
                {"user_id": user_id},
                {
                    "$set": {
                        "scheduled_for_deletion": True,
                    }
                },
            )

            return True

        except Exception as e:
            logger.error(f"COMPLIANCE_SERVICE: Failed to delete user data {e}")
            return False

    @staticmethod
    async def get_data_retention_stats() -> Dict[str, Any]:
        """Get statistics fort data retention compliance"""

        db = get_database_service().database

        # Count users scheduled for deletion
        deletion_pipeline = [
            {
                "$match": {"scheduled_for_deletion": True},
            },
            {"$count": "count"},
        ]

        cursor = await db.documents.aggregate(deletion_pipeline)
        deletion_stats = await cursor.to_list(length=1)

        return {
            "documents_scheduled_for_deletion": deletion_stats[0]["count"]
            if deletion_stats
            else 0,
            "retention_period_days": 30,  # Configurable
            "last_cleanup_run": datetime.now().isoformat(),
        }
