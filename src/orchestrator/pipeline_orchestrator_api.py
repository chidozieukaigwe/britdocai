"""
FastAPI endpoints for the Pipeline Orchestrator.
Provides user-facing API for end-to-end invoice processing.
"""
import logging
import tempfile
import subprocess
import asyncio
import re
import uuid
from typing import Union
from datetime import datetime
from pathlib import Path


from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, UploadFile, File, Form, status, Query
from fastapi.responses import JSONResponse


from orchestrator.pipeline_orchestrator import PipelineOrchestrator
from ocr_engine.config.dependencies import get_pipeline_orchestrator, get_file_virus_scanner

# User management imports
from user_management.auth.auth import get_current_user, get_current_active_user
from user_management.models.user_models import UserDB, UserRole
from user_management.models.permissions import Permission

logger = logging.getLogger("orchestrator.api.pipeline.api.v1.pipeline_api")

router = APIRouter(prefix="/pipeline", tags=["pipeline"])

class FilePathSanitizer:
    """Sanitize and validate file paths for security"""

    ALLOWED_FILENAME_CHARS = r'^[a-zA-Z0-9\-_\.\s\(\)\[\]]+$'
    BLACKLISTED_PATTERNS = [
        r'\.\./', r'\.\.\\', r'/', r'\\', r':',
        r'\|\|', r'&&', r';', r'`', r'\$\(',
    ]

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        if not filename:
            return "unknown.pdf"

        filename = filename.replace('\0', '')
        sanitized = re.sub(r'[^\w\-_. ()\[\]]', '_', filename)

        if not sanitized.lower().endswith('.pdf'):
            sanitized = sanitized + '.pdf'

        return sanitized[:255]

    @staticmethod
    def validate_file_path(file_path: Union[str, Path]) -> bool:
        try:
            path = Path(file_path).resolve()
            path_str = str(path)

            for pattern in FilePathSanitizer.BLACKLISTED_PATTERNS:
                if re.search(pattern, path_str, re.IGNORECASE):
                    logger.warning(f"Blacklisted pattern in path: {pattern}")
                    return False

            temp_dir = Path("/tmp").resolve()
            if not str(path).startswith(str(temp_dir)):
                logger.warning(f"Path outside temp directory: {path}")
                return False

            return True
        except Exception as e:
            logger.error(f"Path validation error: {e}")
            return False

    @staticmethod
    def create_secure_temp_path(original_filename: str) -> Path:
        sanitized_name = FilePathSanitizer.sanitize_filename(original_filename)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = str(uuid.uuid4())[:8]
        safe_filename = f"{timestamp}_{unique_id}_{sanitized_name}"

        temp_dir = Path(tempfile.gettempdir()) / "ocr_uploads"
        temp_dir.mkdir(exist_ok=True, mode=0o700)

        return temp_dir / safe_filename

# ==================== INITIALIZE SECURITY ====================

virus_scanner = get_file_virus_scanner()


class PipelinePermissionChecker:
    """Permission checker for pipeline operations"""

    @staticmethod
    def check_upload_permission(user: UserDB) -> bool:
        required_permissions = [Permission.DOCUMENT_UPLOAD]
        user_permissions = user.permissions

        for perm in required_permissions:
            if perm not in user_permissions:
                logger.warning(f"User {user.id} missing permission {perm.value}")
                return False
        return True

    @staticmethod
    def check_process_permission(user: UserDB) -> bool:
        required_permissions = [Permission.DOCUMENT_PROCESS]
        user_permissions = user.permissions

        for perm in required_permissions:
            if perm not in user_permissions:
                logger.warning(f"User {user.id} missing permission {perm.value}")
                return False
        return True

    @staticmethod
    def check_read_permission(user: UserDB, requested_user_id: str = None) -> bool:
        user_permissions = user.permissions

        if user.role in [UserRole.ADMIN, UserRole.INTERNAL]:
            return Permission.DOCUMENT_READ_ALL in user_permissions

        if requested_user_id and requested_user_id != user.id:
            logger.warning(f"User {user.id} attempted to access user {requested_user_id}'s data")
            return False

        return Permission.DOCUMENT_READ_OWN in user_permissions

@router.post("/process-invoice")
async def process_invoice(
        background_tasks: BackgroundTasks,
        file: UploadFile = File(..., description="PDF invoice file"),
        current_user: UserDB = Depends(get_current_active_user),
        orchestrator: PipelineOrchestrator = Depends(get_pipeline_orchestrator),
):
    """
    Process a PDF invoice through the complete pipeline.

    Requires authentication and DOCUMENT_UPLOAD, DOCUMENT_PROCESS permissions.

    Returns job_id immediately, processing happens in background.
    """
    # Check permissions
    if not PipelinePermissionChecker.check_upload_permission(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions: DOCUMENT_UPLOAD permission required"
        )

    if not PipelinePermissionChecker.check_process_permission(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions: DOCUMENT_PROCESS permission required"
        )

    # Validate file type
    if not file.filename or not file.filename.lower().endswith('.pdf'):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported"
        )

    # Validate file size (50MB limit)
    MAX_FILE_SIZE = 50 * 1024 * 1024
    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)

    if file_size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size is {MAX_FILE_SIZE // (1024 * 1024)}MB."
        )

    if file_size == 0:
        raise HTTPException(
            status_code=400,
            detail="File is empty"
        )

    # Sanitize filename
    sanitized_filename = FilePathSanitizer.sanitize_filename(file.filename)

    # Create secure temp path
    temp_path = FilePathSanitizer.create_secure_temp_path(sanitized_filename)

    try:
        # Save uploaded file to secure location
        content = await file.read()
        temp_path.write_bytes(content)

        # Validate path security
        if not FilePathSanitizer.validate_file_path(temp_path):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid file path detected"
            )

        # VIRUS SCANNING - CRITICAL
        scan_result = await virus_scanner.scan_file(temp_path)

        if scan_result.get("infected", False):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File failed virus scan. Please upload a clean file."
            )

        # Start pipeline processing with authenticated user
        job_id = await orchestrator.process_invoice(
            pdf_file_path=temp_path,
            user_id=current_user.id,
            original_filename=sanitized_filename
        )

        logger.info(f"Invoice processing job started", extra={
            "job_id": job_id,
            "user_id": current_user.id,
            "user_email": current_user.email,
            "user_role": current_user.role.value,
            "filename": sanitized_filename,
            "file_size": file_size,
            "virus_scan": scan_result
        })

        return JSONResponse({
            "job_id": job_id,
            "status": "processing_started",
            "message": f"Use job_id to check status"
        })

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to start invoice processing: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to start processing: {str(e)}"
        )
    finally:
        # Clean up temp file
        temp_path.unlink(missing_ok=True)



@router.get("/jobs/{job_id}/status")
async def get_job_status(
        job_id: str,
        current_user: UserDB = Depends(get_current_active_user),
        orchestrator: PipelineOrchestrator = Depends(get_pipeline_orchestrator),
):
    """
    Get current status of a pipeline job.

    Requires authentication and appropriate read permissions.
    Returns detailed step-by-step progress.
    """
    try:
        job_status = await orchestrator.get_job_status(job_id)

        if not job_status:
            raise HTTPException(
                status_code=404,
                detail=f"Job {job_id} not found"
            )

        if job_status['user_id'] != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied to job {job_id}"
            )

        # Check if user has permission to view this job
        job_user_id = job_status.user_id if hasattr(job_status, 'user_id') else None
        if not PipelinePermissionChecker.check_read_permission(current_user, job_user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have permission to view this job"
            )

        return JSONResponse(status)

    except Exception as e:
        logger.error(f"Failed to get job status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/jobs/{job_id}/result")
async def get_job_result(
        job_id: str,
        current_user: UserDB = Depends(get_current_active_user),
        orchestrator: PipelineOrchestrator = Depends(get_pipeline_orchestrator),
):
    """
    Get final result of a completed pipeline job.

    Requires authentication and appropriate read permissions.
    Returns extracted invoice data with validation results.
    """

    try:

        job_status = await orchestrator.get_job_status(job_id)

        if not job_status:
            raise HTTPException(
                status_code=404,
                detail=f"Job {job_id} not found"
            )

        if job_status['user_id'] != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied to job {job_id}"
            )

        result = await orchestrator.get_job_result(job_id)

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Job {job_id} not found"
            )

        if result.get("status") != "complete":
            if result.get("status") == "failed":
                return JSONResponse({
                    "job_id": job_id,
                    "status": "failed",
                    "error": result.get("error")
                })
            else:
                raise HTTPException(
                    status_code=202,
                    detail="Job is still processing",
                    headers={"Retry-After": "5"}
                )

        return JSONResponse(result)

    except Exception as e:
        logger.error(f"Failed to get job result: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/health")
async def health_check():
    """Health check."""
    return JSONResponse({"status": "healthy", "service": "britdocai"})