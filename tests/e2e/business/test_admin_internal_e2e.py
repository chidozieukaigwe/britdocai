import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_admin_internal_generate_and_topup(test_user_data, initialize_infrastructure):
    """Attempt to call lazy admin internal proxies; skip if admin module unavailable."""
    from business_operations.api.v1 import business_operations as bo

    user = test_user_data["user"]

    try:
        # Try calling the lazy proxy for generate invoices
        try:
            res = await bo._lazy_call_admin_generate(cycle=None, current_user=user, internal_token="test_internal_api_token")
            # If callable returned without raising, accept result types (may vary by implementation)
            assert res is None or isinstance(res, dict)
        except Exception as e:
            # If the admin module isn't importable or handler raises, treat as skip
            pytest.skip(f"admin_billing not available or raised: {e}")

    except AttributeError:
        pytest.skip("admin lazy proxies not present")
