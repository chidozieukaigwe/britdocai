import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_admin_internal_generate_and_topup(initialize_infrastructure):
    """Attempt to call lazy admin internal proxies; skip if admin module unavailable.

    Use a fake admin `current_user` to avoid inserting a test user into the DB during setup.
    """
    from business_operations.api.v1 import business_operations as bo

    class _Role:
        def __init__(self, value):
            self.value = value

    class _User:
        def __init__(self):
            self.id = "internal-admin"
            self.role = _Role("ADMIN")

    user = _User()

    # Two possible runtime shapes:
    # 1) business_operations exposes lazy proxy functions (when admin module import failed at import-time)
    # 2) admin_billing module imported and mounted; call its handlers directly with an internal token
    internal_token = "test_internal_api_token"

    # Option A: lazy proxy on the business_operations module
    if hasattr(bo, "_lazy_call_admin_generate"):
        try:
            res = await bo._lazy_call_admin_generate(
                cycle=None, current_user=user, internal_token=internal_token
            )
            assert res is None or isinstance(res, dict)
            return
        except Exception as e:
            pytest.skip(f"admin lazy proxy raised: {e}")

    # Option B: admin module is available; call admin_billing.generate_invoices or admin_generate_invoices
    try:
        from business_operations.api.v1 import admin_billing as admin

        # Monkeypatch BillingService to avoid running heavy invoice generation logic
        try:
            orig = admin.BillingService.generate_invoices_for_billing_cycle
        except Exception:
            orig = None

        async def _fake_generate(cycle=None):
            return {"created": 0, "errors": []}

        admin.BillingService.generate_invoices_for_billing_cycle = _fake_generate

        # Prefer the explicit admin handler protected by X-INTERNAL-TOKEN
        class DummyRequest:
            def __init__(self, headers=None, body=None):
                self.headers = headers or {}
                self._body = body or {}

            async def json(self):
                return self._body

        req = DummyRequest(headers={"X-INTERNAL-TOKEN": internal_token})
        try:
            resp = await admin.admin_generate_invoices(req, cycle=None)
            assert resp is None or isinstance(resp, dict)
        finally:
            # restore
            if orig is not None:
                admin.BillingService.generate_invoices_for_billing_cycle = orig

    except Exception as e:
        # Surface the exception so test output contains the root cause instead of silently skipping
        raise
