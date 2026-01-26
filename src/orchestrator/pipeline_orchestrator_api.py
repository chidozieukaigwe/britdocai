"""
FastAPI endpoints for MVP.
"""
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
import logging
import tempfile
import os

from orchestrator.pipeline_orchestrator import PipelineOrchestrator


app = FastAPI(title="UK Invoice Processing MVP")
logger = logging.getLogger("mvp.api")

# Global pipeline instance
pipeline = None

@app.on_event("startup")
async def startup_event():
    """Initialize pipeline on startup."""
    global pipeline

    try:
        # Import existing services
        from ocr_engine.ocr.cleaners.uk_vat_invoice_cleaner import UKVATInvoiceCleaner
        from uk_invoice_processing.service import UKInvoiceProcessingService

        # Get MongoDB collection
        from pymongo import MongoClient
        client = MongoClient("mongodb://localhost:27017")
        db = client["invoice_processing"]
        collection = db["mvp_jobs"]

        # Initialize services
        ocr_cleaner = UKVATInvoiceCleaner(default_lang="en")
        uk_service = UKInvoiceProcessingService(
            enable_hmrc_validation=True,
            enable_mtd_transformation=True
        )

        # Create MVP pipeline
        pipeline = MVPPipeline({
            "mongo_collection": collection,
            "ocr_cleaner": ocr_cleaner,
            "uk_invoice_service": uk_service
        })

        logger.info("MVP Pipeline initialized successfully")

    except Exception as e:
        logger.error(f"Failed to initialize pipeline: {e}")
        raise

@app.post("/process-invoice")
async def process_invoice(
    file: UploadFile = File(...),
    user_id: str = "default_user"
):
    """Process uploaded invoice PDF."""
    if not pipeline:
        raise HTTPException(status_code=503, detail="Service unavailable")

    try:
        # Save uploaded file temporarily
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
            content = await file.read()
            tmp_file.write(content)
            tmp_path = tmp_file.name

        # Start processing
        job_id = await pipeline.process_invoice(
            pdf_file_path=tmp_path,
            user_id=user_id,
            original_filename=file.filename
        )

        # Clean up temp file
        os.unlink(tmp_path)

        return JSONResponse({
            "job_id": job_id,
            "status": "processing_started",
            "message": f"Use job_id to check status"
        })

    except Exception as e:
        logger.error(f"Failed to process invoice: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/jobs/{job_id}/status")
async def get_job_status(job_id: str):
    """Get job status."""
    if not pipeline:
        raise HTTPException(status_code=503, detail="Service unavailable")

    try:
        status = await pipeline.get_job_status(job_id)
        return JSONResponse(status)
    except Exception as e:
        logger.error(f"Failed to get job status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/jobs/{job_id}/result")
async def get_job_result(job_id: str):
    """Get job result."""
    if not pipeline:
        raise HTTPException(status_code=503, detail="Service unavailable")

    try:
        result = await pipeline.get_job_result(job_id)
        return JSONResponse(result)
    except Exception as e:
        logger.error(f"Failed to get job result: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    """Health check."""
    return JSONResponse({"status": "healthy", "service": "uk_invoice_mvp"})