"""
Minimal job management for MVP.
No factories, no caches, no managers - just job tracking.
"""
import uuid
import logging
from datetime import datetime
from typing import Dict, Any, Optional, List
from enum import Enum

logger = logging.getLogger("mvp.job_manager")


class JobStatus(str, Enum):
    """Simple job status tracking"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETE = "complete"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobManager:
    """
    MVP job management - stores job data in MongoDB with minimal overhead.
    """

    def __init__(self, mongo_collection):
        """
        Initialize with MongoDB collection.

        Args:
            mongo_collection: MongoDB collection for job storage
        """
        self.collection = mongo_collection
        logger.info("SimpleJobManager initialized")

    async def create_job(self, user_id: str, filename: str = None) -> str:
        """
        Create new job entry.

        Returns:
            job_id: Unique job identifier
        """
        job_id = f"inv_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

        job_data = {
            "job_id": job_id,
            "user_id": user_id,
            "status": JobStatus.PENDING.value,
            "current_step": "initializing",
            "filename": filename,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "steps": {},
            "result": None,
            "error": None
        }

        if self.collection:
            await self.collection.insert_one(job_data.copy())

        logger.info(f"Created job: {job_id} for user {user_id}")
        return job_id

    async def update_status(self, job_id: str, status: str, result: Dict = None, error: str = None):
        """Update job status."""
        update_data = {
            "status": status,
            "updated_at": datetime.now()
        }

        if result:
            update_data["result"] = result
        if error:
            update_data["error"] = error

        if self.collection:
            await self.collection.update_one(
                {"job_id": job_id},
                {"$set": update_data}
            )

        logger.debug(f"Job {job_id} -> {status}")

    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get job status/result."""
        if not self.collection:
            return None

        job = await self.collection.find_one({"job_id": job_id})
        if job:
            job["_id"] = str(job["_id"])
            return job

        return None