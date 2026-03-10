"""
Minimal job management for MVP.
No factories, no caches, no managers - just job tracking.
"""
import logging
import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

import sentry_sdk

from orchestrator.models.job_models import JobStatus

logger = logging.getLogger("mvp.job_manager")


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
        logger.info(
            f"SimpleJobManager initialized with collection: {mongo_collection is not None}"
        )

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
            "error": None,
        }

        # FIX: Explicitly check for None instead of truthy test
        if self.collection is not None:
            try:
                # Record insert result for debugging
                res = await self.collection.insert_one(job_data.copy())
                cid = getattr(res, "inserted_id", None)
                coll_name = getattr(self.collection, "name", None)
                db_name = getattr(
                    getattr(self.collection, "database", None), "name", None
                )
                logger.info(
                    f"Job inserted into MongoDB: {job_id}, inserted_id={cid}, db={db_name}, coll={coll_name}"
                )
            except Exception as e:
                logger.error(f"Failed to insert job {job_id} into MongoDB: {str(e)}")
                try:
                    sentry_sdk.capture_exception(e)
                except Exception:
                    logger.debug("sentry capture failed for job insert", exc_info=True)
                # Still return job_id even if DB insertion fails
                # This allows the system to continue processing
        else:
            logger.warning(
                f"No MongoDB collection available, job {job_id} not persisted"
            )

        logger.info(f"Created job: {job_id} for user {user_id}")
        return job_id

    async def update_status(
        self,
        job_id: str,
        status: str,
        current_step: str = None,
        result: Dict = None,
        error: str = None,
    ):
        """Update job status."""
        update_data = {"status": status, "updated_at": datetime.now()}

        if current_step:
            update_data["current_step"] = current_step
        if result is not None:
            update_data["result"] = result
        if error:
            update_data["error"] = error
        elif status == "complete" and result is None:
            # Ensure complete jobs have at least empty result
            update_data["result"] = {}

        # FIX: Explicitly check for None
        if self.collection is not None:
            try:
                coll_name = getattr(self.collection, "name", None)
                db_name = getattr(
                    getattr(self.collection, "database", None), "name", None
                )
                res = await self.collection.update_one(
                    {"job_id": job_id}, {"$set": update_data}
                )
                matched = getattr(res, "matched_count", None)
                modified = getattr(res, "modified_count", None)
                logger.info(
                    f"Job {job_id} status updated in MongoDB: {status}, step: {current_step}, matched={matched}, modified={modified}, db={db_name}, coll={coll_name}"
                )
            except Exception as e:
                logger.error(
                    f"Failed to update job {job_id} status in MongoDB: {str(e)}"
                )
                try:
                    sentry_sdk.capture_exception(e)
                except Exception:
                    logger.debug("sentry capture failed for job update", exc_info=True)
                # Continue execution even if DB update fails
        else:
            logger.warning(
                f"No MongoDB collection available, job {job_id} status not updated"
            )

        logger.debug(f"Job {job_id} -> {status} ({current_step})")

    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Get job status/result."""
        # FIX: Explicitly check for None
        if self.collection is None:
            logger.warning(f"No MongoDB collection available, cannot get job {job_id}")
            return None

        try:
            job = await self.collection.find_one({"job_id": job_id})

            if job:
                # Convert ObjectId to string
                job["_id"] = str(job["_id"])
                return job

            return None
        except Exception as e:
            logger.error(f"Failed to get job {job_id} from MongoDB: {str(e)}")
            try:
                sentry_sdk.capture_exception(e)
            except Exception:
                logger.debug("sentry capture failed for job get", exc_info=True)
            return None
