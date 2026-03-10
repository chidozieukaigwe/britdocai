# Create a new file: orchestrator/models/job_models.py
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    """Job status enum."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETE = "complete"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobStatusResponse(BaseModel):
    """Simple Pydantic model for job status API response."""

    job_id: str
    user_id: str
    status: str
    current_step: Optional[str] = None
    filename: Optional[str] = None
    created_at: str  # Will be ISO string
    updated_at: str  # Will be ISO string
    steps: Dict[str, Any] = Field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    @classmethod
    def from_mongo_doc(cls, mongo_doc: Dict[str, Any]) -> "JobStatusResponse":
        """Create response from MongoDB document, converting datetimes."""
        # Convert datetime objects to ISO strings
        doc_copy = mongo_doc.copy()

        # Handle _id if present
        if "_id" in doc_copy:
            doc_copy.pop("_id", None)

        # Convert datetime fields to ISO strings
        datetime_fields = ["created_at", "updated_at"]
        for field in datetime_fields:
            if field in doc_copy and isinstance(doc_copy[field], datetime):
                doc_copy[field] = doc_copy[field].isoformat()

        return cls(**doc_copy)
