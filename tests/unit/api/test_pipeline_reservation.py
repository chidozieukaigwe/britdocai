import io
import tempfile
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
async def test_api_performs_reservation(monkeypatch, tmp_path):
    # Prepare a minimal 1-page PDF bytes so PdfReader can count pages
    pdf_bytes = b"%PDF-1.1\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R >>\nendobj\n4 0 obj\n<< /Length 5 >>\nstream\nBT /F1 12 Tf 72 712 Td (Hi) Tj ET\nendstream\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"

    upload = DummyUpload("test.pdf", pdf_bytes)

    # Monkeypatch file sanitiser / path helpers to use tmp_path
    monkeypatch.setattr(api_mod.FilePathSanitizer, "sanitize_filename", lambda n: n)

    def fake_create_secure_temp_path(name):
        p = tmp_path / name
        return p

    monkeypatch.setattr(
        api_mod.FilePathSanitizer,
        "create_secure_temp_path",
        fake_create_secure_temp_path,
    )
    monkeypatch.setattr(api_mod.FilePathSanitizer, "validate_file_path", lambda p: True)

    # Monkeypatch virus scanner
    class FakeScanner:
        async def scan_file(self, path):
            return {"scanned": True, "infected": False}

    monkeypatch.setattr(api_mod, "virus_scanner", FakeScanner())

    # Monkeypatch tier resolution and feature gating
    monkeypatch.setattr(api_mod, "resolve_user_tier", AsyncMock(return_value="starter"))
    monkeypatch.setattr(
        api_mod,
        "flags_for_tier",
        lambda t: {
            "enable_hmrc_validation": True,
            "enable_mtd_transformation": True,
            "enable_address_parsing": True,
        },
    )
    monkeypatch.setattr(api_mod, "max_pages_for_tier", lambda t: 100)

    # Monkeypatch config to disable page gating for simplicity
    class Cfg:
        enable_page_count_gating = False

    monkeypatch.setattr(api_mod, "get_config", lambda: Cfg)

    # Avoid PDF parsing in unit test: stub page counting
    monkeypatch.setattr(api_mod, "count_pdf_pages", lambda content: 1)

    # Prepare a fake current_user (use Permission enums expected by permission checks)
    from user_management.models.permissions import Permission
    from user_management.models.user_models import UserRole

    current_user = SimpleNamespace(
        id="user123",
        email="u@example.com",
        role=UserRole.END_USER,
        permissions=[Permission.DOCUMENT_UPLOAD, Permission.DOCUMENT_PROCESS],
    )

    # Prepare subscription service mock and orchestrator mock
    subscription_mock = AsyncMock()
    subscription_mock.check_and_reserve = AsyncMock(
        return_value={"allowed": True, "remaining": 10, "tier": "starter"}
    )
    subscription_mock.get_subscription = AsyncMock(return_value=None)

    orchestrator_mock = AsyncMock()
    orchestrator_mock.process_invoice = AsyncMock(return_value="job_api_reserve")
    orchestrator_mock.cleanup_job_file = AsyncMock()

    # Run handler
    background = BackgroundTasks()

    res = await api_mod.process_invoice(
        background,
        upload,
        current_user=current_user,
        quota_ok=True,
        orchestrator=orchestrator_mock,
        subscription_service=subscription_mock,
    )

    # subscription_service.check_and_reserve must have been awaited with documents=1
    subscription_mock.check_and_reserve.assert_awaited()
    args, kwargs = subscription_mock.check_and_reserve.await_args
    assert kwargs.get("documents") == 1 or (len(args) >= 2 and args[1] == 1)

    # Handler should return a JSONResponse-like object with job_id
    assert getattr(res, "status_code", 200) == 200
    assert (
        "job_id" in res.body.decode("utf-8")
        or res.json().get("job_id") == "job_api_reserve"
    )
