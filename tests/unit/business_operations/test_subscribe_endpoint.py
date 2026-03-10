import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

# Avoid importing application modules at module import time to prevent infrastructure calls.


@pytest.mark.unit
def test_subscribe_creates_subscription():
    fake_user = Mock()
    fake_user.id = "user123"
    fake_user.permissions = ["DOCUMENT_READ_OWN"]
    fake_user.role = Mock()
    fake_user.role.value = "END_USER"

    with patch(
        "business_operations.api.v1.business_operations.get_subscription_service"
    ) as mock_dep:
        svc = Mock()
        svc.get_subscription = AsyncMock(return_value=None)
        svc.create_subscription = AsyncMock(return_value=None)
        # ensure update_subscription is async in tests (service may be sync in some contexts)
        svc.update_subscription = AsyncMock(return_value=None)
        mock_dep.return_value = svc

        # Provide a fake DB service to satisfy any imports that reference get_database_service during module import
        class _FakeCollection:
            async def find_one(self, *args, **kwargs):
                return None

            async def insert_one(self, *args, **kwargs):
                class R:
                    pass

                return R()

            async def update_one(self, *args, **kwargs):
                class R:
                    matched_count = 0

                return R()

            async def aggregate(self, *args, **kwargs):
                class Cursor:
                    async def to_list(self, length=None):
                        return []

                return Cursor()

        class _FakeDB:
            def __init__(self):
                self.documents = _FakeCollection()
                self.ocr_results = _FakeCollection()
                self.users = _FakeCollection()
                self.audit_logs = _FakeCollection()
                self.pdf_jobs = _FakeCollection()
                self.ocr_cleaning_jobs = _FakeCollection()
                self.refresh_tokens = _FakeCollection()
                self.email_verification_tokens = _FakeCollection()
                self.password_reset_tokens = _FakeCollection()
                self.token_blacklist = _FakeCollection()
                self.usage_records = _FakeCollection()
                self.quota_limits = _FakeCollection()
                self.billing_invoices = _FakeCollection()
                self.zone_configs = _FakeCollection()
                self.pipeline_orchestration_jobs = _FakeCollection()
                self.pipeline_orchestration_job_artifacts = _FakeCollection()
                self.tagging_configs = _FakeCollection()
                self.review_manager = _FakeCollection()
                self.document_registry = _FakeCollection()
                self.training_data_batches = _FakeCollection()
                self.gdpr_audit_logs = _FakeCollection()

        fake_db_service = Mock()
        fake_db_service.database = _FakeDB()

        with patch(
            "ocr_engine.config.dependencies.get_database_service",
            return_value=fake_db_service,
        ):
            # Call the route function directly to avoid FastAPI app/middleware startup
            async def run():
                from business_operations.api.v1.business_operations import \
                    subscribe

                result = await subscribe(
                    tier="starter", current_user=fake_user, subscription_service=svc
                )
                return result

            res = asyncio.get_event_loop().run_until_complete(run())
        assert isinstance(res, dict)
        assert res["tier"] == "starter"
        assert res["monthly_quota"] == 500
