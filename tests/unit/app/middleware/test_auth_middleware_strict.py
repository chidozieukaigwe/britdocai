import os
from types import SimpleNamespace

import pytest
from fastapi import Request
from starlette.datastructures import Headers

from app.middleware.auth_middleware import auth_middleware


class DummyCallNext:
    def __init__(self):
        self.called = False

    async def __call__(self, request):
        self.called = True
        return SimpleNamespace(status_code=200)


@pytest.mark.asyncio
async def test_auth_middleware_strict_requires_token(monkeypatch):
    monkeypatch.setenv("AUTH_MIDDLEWARE_STRICT", "true")

    # Build a fake Request with path /api/test and no Authorization header
    scope = {"type": "http", "method": "GET", "path": "/api/test", "headers": []}
    req = Request(scope)
    call_next = DummyCallNext()

    with pytest.raises(Exception):
        await auth_middleware(req, call_next)


@pytest.mark.asyncio
async def test_auth_middleware_lenient_allows_missing_token(monkeypatch):
    monkeypatch.setenv("AUTH_MIDDLEWARE_STRICT", "false")

    scope = {"type": "http", "method": "GET", "path": "/api/test", "headers": []}
    req = Request(scope)
    call_next = DummyCallNext()

    res = await auth_middleware(req, call_next)
    assert call_next.called
