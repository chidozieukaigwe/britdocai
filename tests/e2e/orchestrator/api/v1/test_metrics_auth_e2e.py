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
    # For Sentry-based metrics, monkeypatch the sentry_metrics counter in-process
    from ocr_engine.metrics import sentry_metrics

    calls = []

    def _fake_inc(outcome, amount=1):
        calls.append((outcome, amount))

    # replace the in-process metric emit
    sentry_metrics.inc_auth_requests_total = _fake_inc

    # Perform login using seeded, verified user
    login_payload = {"email": email, "password": password}
    lresp = await client.post("/api/auth/login", json=login_payload)
    assert lresp.status_code == 200

    # Perform login and wait for our sentry_metrics wrapper to be called
    deadline = time.time() + 5
    await asyncio.sleep(0)  # allow any startup hooks
    # Perform login using seeded, verified user
    login_payload = {"email": email, "password": password}
    lresp = await client.post("/api/auth/login", json=login_payload)
    assert lresp.status_code == 200

    while time.time() < deadline:
        if any(outcome == "success" for outcome, _ in calls):
            break
        await asyncio.sleep(0.2)

    assert any(outcome == "success" for outcome, _ in calls)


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
        pytest.skip(
            "External API mode: metrics e2e adjusted for in-process Sentry mocks"
        )
    else:
        # In-process app mode
        from app.main import app

        async with httpx.AsyncClient(
            app=app, base_url="http://test", timeout=30.0
        ) as client:
            await _run_flow_and_assert(client, email, password)
