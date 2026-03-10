import asyncio
import os
import time

import httpx
import pytest

pytestmark = pytest.mark.e2e


def _parse_auth_success(metrics_text: str) -> float:
    """Return the value of auth_requests_total with outcome="success" from Prometheus text."""
    for line in metrics_text.splitlines():
        if line.startswith("auth_requests_total") and 'outcome="success"' in line:
            try:
                return float(line.split()[-1])
            except Exception:
                return 0.0
    return 0.0


async def _run_flow_and_assert(client: httpx.AsyncClient, email: str, password: str):
    # Read metrics before
    resp = await client.get("/metrics")
    assert resp.status_code == 200
    before = _parse_auth_success(resp.text)

    # Perform login using seeded, verified user
    login_payload = {"email": email, "password": password}
    lresp = await client.post("/api/auth/login", json=login_payload)
    assert lresp.status_code == 200

    # Poll metrics for up to 5s for counter to increase
    deadline = time.time() + 5
    after = None
    while time.time() < deadline:
        resp = await client.get("/metrics")
        if resp.status_code != 200:
            await asyncio.sleep(0.2)
            continue
        after = _parse_auth_success(resp.text)
        if after >= before + 1.0:
            break
        await asyncio.sleep(0.2)

    assert after is not None and after >= before + 1.0


@pytest.mark.asyncio
async def test_auth_metrics_increment(initialize_infrastructure, test_user_data):
    """Deterministic E2E: seed verified user in DB and assert auth metric increments on login."""
    # test_user_data provides: {user, email, password, user_id, user_doc}
    email = test_user_data["email"]
    password = test_user_data["password"]

    # Detect external API usage (dockerized test-runner talking to test-api)
    external_api = os.environ.get("API_URL") or os.environ.get("TEST_API_URL") or None
    use_external = (
        os.environ.get("E2E_ONLY", "false").lower() == "true"
        or bool(os.environ.get("USE_EXTERNAL_API"))
        or bool(external_api)
    )

    if use_external:
        base_url = external_api or "http://test-api:8000"
        async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
            await _run_flow_and_assert(client, email, password)
    else:
        # In-process app mode
        from app.main import app

        async with httpx.AsyncClient(
            app=app, base_url="http://test", timeout=30.0
        ) as client:
            await _run_flow_and_assert(client, email, password)
