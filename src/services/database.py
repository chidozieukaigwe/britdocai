# services/database.py
import logging
import uuid
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone
import inspect

try:
    from datetime import UTC
except ImportError:
    # Python < 3.11 compatibility
    UTC = timezone.utc
from bson import ObjectId
from ocr_engine.config.infrastructure.registry import infrastructure_registry
from ocr_engine.config.infrastructure.cloud_paths import CloudPathService

logger = logging.getLogger("services.database")

class DatabaseService:
    """MongoDB business logic service - NO connection management"""

    def __init__(self):
        # Get infrastructure from registry
        self.database = infrastructure_registry.get("mongodb_database")

        if self.database is None:
            raise RuntimeError("MongoDB database not initialized. Run bootstrap first.")

        # Initialize collections
        self.documents = self.database.documents
        self.ocr_results = self.database.ocr_results
        self.users = self.database.users
        self.audit_logs = self.database.audit_logs
        self.pdf_jobs = self.database.pdf_jobs
        self.ocr_cleaning_jobs = self.database.ocr_cleaning_jobs
        self.refresh_tokens = self.database.refresh_tokens
        self.email_verification_tokens = self.database.email_verification_tokens
        self.password_reset_tokens = self.database.password_reset_tokens
        self.token_blacklist = self.database.token_blacklist
        self.usage_records = self.database.usage_records
        self.quota_limits = self.database.quota_limits
        self.subscriptions = self.database.subscriptions
        self.billing_invoices = self.database.billing_invoices
        self.zone_configs = self.database.zone_configs
        self.pipeline_orchestration_jobs = self.database.pipeline_orchestration_jobs
        self.pipeline_orchestration_job_artifacts = self.database.pipeline_orchestration_job_artifacts
        self.tagging_configs = self.database.tagging_configs
        self.review_manager = self.database.review_manager
        self.document_registry = self.database.document_registry
        self.training_data_batches = self.database.training_data_batches
        self.gdpr_audit_logs = self.database.gdpr_audit_logs

        # Short-term Motor sanity checks: ensure collections expose async methods as expected
        try:
            self._ensure_async_collections()
        except Exception:
            # Don't fail init in test environments; just log the issue for visibility
            logger.exception("Database collection async validation failed")

    # ============ DOCUMENT BUSINESS LOGIC ============

    async def save_document_metadata(self, document_data: Dict[str, Any]) -> str:
        """Save document metadata - BUSINESS LOGIC"""
        try:
            if 'document_id' not in document_data:
                document_data['document_id'] = str(ObjectId())

            now = datetime.now(UTC)
            document_data.update({
                'created_at': now,
                'updated_at': now,
                'status': 'uploaded'
            })

            result = await self.documents.insert_one(document_data)
            logger.info(f"Document saved with ID: {document_data['document_id']}")
            return document_data['document_id']

        except Exception as e:
            logger.error(f"Failed to save document metadata: {str(e)}")
            raise

    async def get_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        """Get document by ID - BUSINESS LOGIC"""
        try:
            document = await self.documents.find_one({"document_id": document_id})
            return self._convert_objectid(document) if document is not None else None
        except Exception as e:
            logger.error(f"Failed to get document {document_id}: {str(e)}")
            raise

    async def update_document_status(self, document_id: str, status: str,
                                     metadata: Optional[Dict] = None) -> bool:
        """Update document status - BUSINESS LOGIC"""
        try:
            update_data = {
                'status': status,
                'updated_at': datetime.now(UTC)
            }

            if metadata:
                update_data.update(metadata)

            result = await self.documents.update_one(
                {"document_id": document_id},
                {"$set": update_data}
            )

            success = result.modified_count > 0
            if success:
                logger.info(f"Document {document_id} status updated to {status}")

            return success

        except Exception as e:
            logger.error(f"Failed to update document status {document_id}: {str(e)}")
            raise

    # ============ OCR RESULTS BUSINESS LOGIC ============

    async def save_ocr_result(self, ocr_data: Dict[str, Any]) -> str:
        """Save OCR processing result - BUSINESS LOGIC"""
        try:
            if 'document_id' not in ocr_data:
                raise ValueError("OCR result must have document_id")

            now = datetime.now(UTC)
            ocr_data.update({
                'created_at': now,
                'updated_at': now
            })

            result = await self.ocr_results.update_one(
                {"document_id": ocr_data['document_id']},
                {"$set": ocr_data},
                upsert=True
            )

            logger.info(f"OCR result saved for document: {ocr_data['document_id']}")
            return ocr_data['document_id']

        except Exception as e:
            logger.error(f"Failed to save OCR result: {str(e)}")
            raise

    # ============ USER BUSINESS LOGIC ============

    async def create_user(self, user_data: Dict[str, Any]) -> str:
        """Create new user - BUSINESS LOGIC"""
        try:
            if 'user_id' not in user_data:
                user_data['user_id'] = str(ObjectId())

            now = datetime.now(UTC)
            user_data.update({
                'created_at': now,
                'updated_at': now,
                'is_active': True,
                'plan': user_data.get('plan', 'free')
            })

            result = await self.users.insert_one(user_data)
            logger.info(f"User created with ID: {user_data['user_id']}")
            return user_data['user_id']

        except Exception as e:
            logger.error(f"Failed to create user: {str(e)}")
            raise

    async def get_user_by_api_key(self, api_key: str) -> Optional[Dict[str, Any]]:
        """Get user by API key - BUSINESS LOGIC"""
        try:
            user = await self.users.find_one(
                {"api_key": api_key, "is_active": True}
            )
            return self._convert_objectid(user) if user is not None else None
        except Exception as e:
            logger.error(f"Failed to get user by API key: {str(e)}")
            raise

    # ============ AUDIT LOGGING BUSINESS LOGIC ============

    async def log_audit_event(self, event_data: Dict[str, Any]):
        """Log audit event - BUSINESS LOGIC"""
        try:
            event_data.update({
                'timestamp': datetime.now(UTC),
                'id': str(ObjectId())
            })

            await self.audit_logs.insert_one(event_data)
            logger.debug(f"Audit event logged: {event_data.get('action')}")

        except Exception as e:
            logger.error(f"Failed to log audit event: {str(e)}")
            # Don't raise - audit logging failure shouldn't break main flow

    # ============ UTILITY METHODS ============

    def _convert_objectid(self, document: Dict) -> Dict:
        """Convert ObjectId to string - UTILITY"""
        # Avoid truthiness evaluation on DB-returned objects; compare explicitly to None
        if document is not None and '_id' in document:
            document['_id'] = str(document['_id'])
        return document

    # ============ BUSINESS HEALTH CHECK ============

    async def health_check(self) -> Dict[str, Any]:
        """Check database business operations health"""
        try:
            # Test basic operations
            test_doc_id = "health_check_" + str(ObjectId())

            # Test insert
            await self.documents.insert_one({
                "document_id": test_doc_id,
                "status": "health_check",
                "created_at": datetime.now(UTC)
            })

            # Test read
            doc = await self.documents.find_one({"document_id": test_doc_id})

            # Test update
            await self.documents.update_one(
                {"document_id": test_doc_id},
                {"$set": {"status": "health_check_complete"}}
            )

            # Cleanup
            await self.documents.delete_one({"document_id": test_doc_id})

            return {
                "healthy": True,
                "message": "Database business operations healthy",
                "operations_tested": ["insert", "read", "update", "delete"]
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"Database business operations failed: {str(e)}",
                "error": str(e)
            }

    async def save_document_with_paths(self, document_data: Dict[str, Any]) -> str:
        """Save document with cloud path information"""

        path_service = CloudPathService()

        document_id = document_data.get('document_id', str(uuid.uuid4()))
        user_id = document_data.get('user_id')

        if not user_id:
            raise ValueError("user_id is required")

        # Generate cloud paths
        s3_uri = path_service.generate_s3_uri(
            "raw_documents",
            uuid=document_id,
            filename=document_data.get('original_filename', 'document.pdf'),
            user_id=user_id
        )

        # Add path information to document
        document_data.update({
            'document_id': document_id,
            'cloud_paths': {
                's3_uri': s3_uri,
                'bucket': path_service.bucket,
                'object_key': path_service.parse_s3_uri(s3_uri)[1],
                'presigned_url': path_service.generate_presigned_url(
                    path_service.parse_s3_uri(s3_uri)[1]
                )
            },
            'storage_provider': 's3',
            'created_at': datetime.now(timezone.utc)
        })

        # Save to database
        result = await self.documents.insert_one(document_data)
        return document_id

    async def get_document_paths(self, document_id: str) -> Optional[Dict[str, Any]]:
        """Get cloud paths for a document"""
        document = await self.documents.find_one(
            {"document_id": document_id},
            {"cloud_paths": 1, "original_filename": 1, "user_id": 1}
        )

        if document is not None and 'cloud_paths' in document:
            return document['cloud_paths']
        return None

    def _ensure_async_collections(self):
        """Sanity-check collections to help ensure Motor (async) driver is in use.

        This is a short-term diagnostic check that logs warnings if common collection
        operations are not coroutine functions. It does not raise by default to avoid
        breaking test harnesses that might use sync stubs; it surfaces issues to logs.
        """
        collections_to_check = [
            'documents', 'ocr_results', 'users', 'audit_logs', 'pdf_jobs',
            'ocr_cleaning_jobs', 'refresh_tokens', 'email_verification_tokens',
            'password_reset_tokens', 'token_blacklist', 'usage_records',
            'quota_limits', 'subscriptions', 'billing_invoices'
        ]

        for name in collections_to_check:
            col = getattr(self, name, None)
            if col is None:
                logger.warning(f"Expected collection '{name}' not present on database object")
                continue

            insert_one = getattr(col, 'insert_one', None)
            find_one = getattr(col, 'find_one', None)

            if insert_one is None or find_one is None:
                logger.warning(f"Collection '{name}' is missing expected async methods")
                continue

            # If functions are present, check whether they are coroutine functions.
            # For Motor, these are coroutine functions that must be awaited.
            try:
                if not inspect.iscoroutinefunction(insert_one):
                    logger.warning(
                        f"Collection '{name}'.insert_one does not appear to be an async coroutine. "
                        "If you're using a sync driver (PyMongo) this short-term fix expects Motor."
                    )
            except Exception:
                # Some test doubles may not behave with inspect; skip gracefully
                logger.debug(f"Could not determine coroutine-ness for collection '{name}'")
