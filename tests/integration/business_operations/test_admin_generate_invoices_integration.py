import os

import requests


def test_admin_generate_invoices_endpoint():
    """Deterministic integration test: call internal admin endpoint to run invoice generation.

    This test assumes the test API is reachable at http://test-api:8000 when run inside
    the test docker-compose network (i.e., via `docker-compose -f docker-compose.test.yml run --rm test-runner`).

    Ensure the test-runner container sets INTERNAL_API_TOKEN to match the API's config
    (the compose file sets a default but we recommend passing via -e).
    """
    api_url = os.getenv("TEST_API_URL", "http://test-api:8000")
    token = os.getenv("INTERNAL_API_TOKEN", "your_internal_api_token_here")

    resp = requests.post(
        f"{api_url}/api/v1/generate-invoices",
        headers={"X-INTERNAL-TOKEN": token},
        timeout=30,
    )

    assert (
        resp.status_code == 200
    ), f"unexpected status: {resp.status_code} body: {resp.text}"
    data = resp.json()
    assert data.get("ok") is True
    summary = data.get("summary") or {}
    assert isinstance(summary, dict)
    assert "created" in summary and "errors" in summary
