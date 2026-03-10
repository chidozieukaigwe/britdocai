from types import SimpleNamespace

import pytest
import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.middleware.auth_middleware import auth_middleware
from app.middleware.sentry_middleware import sentry_middleware


@pytest.fixture(autouse=True)
def patch_sentry(monkeypatch):
    calls = {}

    def fake_capture_exception(exc):
        calls["called"] = True
        calls["exc"] = exc

    monkeypatch.setattr(sentry_sdk, "capture_exception", fake_capture_exception)
    return calls


@pytest.fixture
def app_with_middleware(monkeypatch):
    app = FastAPI()

    # Provide a config with a Sentry DSN so the Sentry middleware activates
    app.state.config = SimpleNamespace(
        monitoring=SimpleNamespace(sentry_dsn="http://example")
    )

    # Register middleware in the same order as application
    app.middleware("http")(sentry_middleware)
    app.middleware("http")(auth_middleware)

    # simple route to inspect current_user_safe
    @app.get("/whoami")
    async def whoami(request: Request):
        cu = getattr(request.state, "current_user_safe", None)
        return cu or {}

    @app.get("/error")
    async def error_route():
        raise RuntimeError("test-exception")

    # Patch auth decode and UserService
    async def fake_get_user_by_id(self, user_id):
        return SimpleNamespace(user_id=user_id, email="test@example.com")

    def fake_decode_jwt(token):
        return {"sub": "123"}

    # Patch the symbols as imported into the middleware module so the middleware
    # uses the fakes (auth_middleware imports these at module import time).
    monkeypatch.setattr(
        "app.middleware.auth_middleware.UserService.get_user_by_id", fake_get_user_by_id
    )
    monkeypatch.setattr(
        "app.middleware.auth_middleware.decode_jwt_token", fake_decode_jwt
    )

    return app


def test_sentry_middleware_enriches_scope_and_handles_exception(
    app_with_middleware, patch_sentry
):
    # Do not re-raise server exceptions so we can assert on the 500 response
    client = TestClient(app_with_middleware, raise_server_exceptions=False)

    # Call whoami with Authorization header to populate request.state.current_user_safe
    headers = {"Authorization": "Bearer faketoken"}
    r = client.get("/whoami", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body.get("user_id") == "123"
    assert body.get("email") == "test@example.com"

    # Now call the error route which should trigger Sentry capture_exception
    r2 = client.get("/error")
    assert r2.status_code == 500
    # X-Request-Id header should be present
    assert "X-Request-Id" in r2.headers

    # Ensure Sentry capture_exception was called
    assert patch_sentry.get("called", False) is True
    assert isinstance(patch_sentry.get("exc"), Exception)
