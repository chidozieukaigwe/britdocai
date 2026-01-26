from typing import Optional, Dict, Any
import logging

from audit_compliance.models.audit_models import AuditLog, AuditAction
from ocr_engine.config.dependencies import get_database_service


logger = logging.getLogger(__name__)

class AuditService:
    @staticmethod
    async def log_action_with_db(
            db,
            action: str,
            user_id: Optional[str] = None,
            user_email: Optional[str] = None,
            user_role: Optional[str] = None,
            resource_id: Optional[str] = None,
            resource_type: Optional[str] = None,
            ip_address: Optional[str] = None,
            user_agent: Optional[str] = None,
            details: Optional[Dict[str, Any]] = None,
            status: str = "success",
            error_message: Optional[str] = None
    ):
        """Log an audit event with explicit database connection (for middleware use)"""
        try:
            audit_log = AuditLog(
                user_id=user_id,
                user_email=user_email,
                user_role=user_role,
                action=action,
                resource_id=resource_id,
                resource_type=resource_type,
                ip_address=ip_address,
                user_agent=user_agent,
                details=details or {},
                status=status,
                error_message=error_message
            )
            await db.audit_logs.insert_one(audit_log.model_dump(by_alias=True))
        except Exception as e:
            logger.error(f"AUDIT_SERVICE: Failed to log audit event: {e}")

    @staticmethod
    async def log_action(
            action: AuditAction,
            user_id: Optional[str] = None,
            user_email: Optional[str] = None,
            user_role: Optional[str] = None,
            resource_id: Optional[str] = None,
            resource_type: Optional[str] = None,
            ip_address: Optional[str] = None,
            user_agent: Optional[str] = None,
            details: Optional[Dict[str, Any]] = None,
            status: str = "success",
            error_message: Optional[str] = None
    ):
        """Log an audit event to the database"""
        try:

            db = get_database_service().database

            audit_log = AuditLog(
                user_id=user_id,
                user_email=user_email,
                user_role=user_role,
                action=action,
                resource_id=resource_id,
                resource_type=resource_type,
                ip_address=ip_address,
                user_agent=user_agent,
                details=details or {},
                status=status,
                error_message=error_message
            )

            await db.audit_logs.insert_one(audit_log.model_dump(by_alias=True))

        except Exception as e:
            logger.error(f"AUDIT_SERVICE: Failed to log audit event: {e}")

    @staticmethod
    async def get_audit_logs(
            user_id: Optional[str] = None,
            action: Optional[AuditAction] = None,
            limit: int = 20,
            skip: int = 0
    ):
        """Retrieve audit logs with filtering"""
        try:
            db = get_database_service().database

            query = {}

            if user_id:
                query["user_id"] = user_id

            if action:
                query["action"] = action

            cursor = db.audit_logs.find(query).sort("timestamp", -1).skip(skip).limit(limit)
            logs = await cursor.to_list(length=limit)
            return [AuditLog(**log) for log in logs]
        except Exception as e:
            logger.error(f"AUDIT_SERVICE: Failed to get audit logs: {e}")


