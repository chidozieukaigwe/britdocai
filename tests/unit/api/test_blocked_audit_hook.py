import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.background import BackgroundTasks

from orchestrator.api.v1 import pipeline_orchestrator_api as api_mod


class DummyUpload:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._content = content
        self.file = io.BytesIO(content)

    async def read(self):
        return self._content


@pytest.mark.asyncio
async def test_api_wires_and_invokes_blocked_audit_hook(monkeypatch, tmp_path):
    # Minimal PDF bytes (we stub page counting so content can be arbitrary)
    upload = DummyUpload("test.pdf", b"not-a-real-pdf-bytes")

    # Monkeypatch file helpers to use tmp_path
    monkeypatch.setattr(api_mod.FilePathSanitizer, "sanitize_filename", lambda n: n)
    monkeypatch.setattr(
        api_mod.FilePathSanitizer, "create_secure_temp_path", lambda n: tmp_path / n
    )
    monkeypatch.setattr(api_mod.FilePathSanitizer, "validate_file_path", lambda p: True)

    # Fake virus scanner
    class FakeScanner:
        async def scan_file(self, path):
            return {"scanned": True, "infected": False}

    monkeypatch.setattr(api_mod, "virus_scanner", FakeScanner())

    # Make the API-level page gating inactive so the per-job hook is exercised inside the UK service
    class Cfg:
        enable_page_count_gating = False

    monkeypatch.setattr(api_mod, "get_config", lambda: Cfg)

    # Stub page counting to 3 pages
    monkeypatch.setattr(api_mod, "count_pdf_pages", lambda content: 3)

    # Tier resolution and flags
    monkeypatch.setattr(api_mod, "resolve_user_tier", AsyncMock(return_value="free"))
    monkeypatch.setattr(
        api_mod,
        "flags_for_tier",
        lambda t: {
            "enable_hmrc_validation": False,
            "enable_mtd_transformation": False,
            "enable_address_parsing": False,
        },
    )
    monkeypatch.setattr(api_mod, "max_pages_for_tier", lambda t: 100)

    # Prepare a fake current_user
    from user_management.models.permissions import Permission
    from user_management.models.user_models import UserRole

    current_user = SimpleNamespace(
        id="user123",
        email="u@example.com",
        role=UserRole.END_USER,
        permissions=[Permission.DOCUMENT_UPLOAD, Permission.DOCUMENT_PROCESS],
    )

    # Subscription service allows reservation
    subscription_mock = AsyncMock()
    subscription_mock.check_and_reserve = AsyncMock(
        return_value={"allowed": True, "remaining": 10, "tier": "free"}
    )
    subscription_mock.get_subscription = AsyncMock(return_value=None)

    # Capture AuditService.log_action calls
    audit_called = AsyncMock()
    monkeypatch.setattr(api_mod.AuditService, "log_action", audit_called)

    # Orchestrator fake will invoke the uk service's audit hook via _maybe_call_audit_hook
    async def fake_process_invoice(
        pdf_file_path, user_id, original_filename, uk_invoice_service, page_count
    ):
        await uk_invoice_service._maybe_call_audit_hook(
            {
                "job_id": "job-123",
                "user_id": user_id,
                "tier": "free",
                "page_count": page_count,
                "reason": "page_count_exceeds_tier_limit",
            }
        )
        return "job123"

    orchestrator_ns = SimpleNamespace(
        process_invoice=fake_process_invoice, cleanup_job_file=AsyncMock()
    )

    # Run handler
    background = BackgroundTasks()

    res = await api_mod.process_invoice(
        background,
        upload,
        current_user=current_user,
        quota_ok=True,
        orchestrator=orchestrator_ns,
        subscription_service=subscription_mock,
    )

    # AuditService.log_action should have been awaited by the API-provided hook
    audit_called.assert_awaited()

    # Ensure the handler returned a job_id
    assert getattr(res, "status_code", 200) == 200
    assert "job_id" in res.body.decode("utf-8") or res.json().get("job_id") == "job123"
