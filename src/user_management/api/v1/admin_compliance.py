import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse

from audit_compliance.services.compliance_service import ComplianceService
from user_management.auth.permission_checker import PermissionChecker
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB

logger = logging.getLogger("user_management.api.v1.admin_compliance")

router = APIRouter()


@router.get("/compliance/stats")
async def get_admin_compliance_stats(
    admin_user: UserDB = Depends(PermissionChecker([Permission.SYSTEM_STATS_READ])),
):
    """Get data retention compliance statistics (admin only)"""
    stats = await ComplianceService.get_data_retention_stats()
    return stats
