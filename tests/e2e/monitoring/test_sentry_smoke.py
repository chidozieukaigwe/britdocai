import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_sentry_middleware_captures_exception_and_returns_500():
    # Provide a fake sentry_sdk module with push_scope and capture_exception
    events = []

    class DummyScope:
        def set_tag(self, k, v):
            pass

        def set_user(self, u):
            pass

        def set_extra(self, k, v):
            pass

    @contextmanager
    def push_scope():
        scope = DummyScope()
        yield scope

    def capture_exception(exc):
        events.append(str(exc))

    dummy = SimpleNamespace(push_scope=push_scope, capture_exception=capture_exception)

    # Inject into sys.modules so `import sentry_sdk` inside middleware will pick it up
    sys.modules["sentry_sdk"] = dummy

    # Build a minimal request-like object expected by the middleware
    class DummyURL:
        def __init__(self, path):
            self.path = path

    class DummyState:
        pass

    class DummyAppState:
        pass

    class DummyApp:
        def __init__(self):
            # monitoring config with a sentinel DSN to enable middleware
            mon = SimpleNamespace(sentry_dsn="fake_dsn")
            self.state = SimpleNamespace(config=SimpleNamespace(monitoring=mon))

    class DummyHeaders(dict):
        def get(self, k, default=None):
            return dict.get(self, k, default)

    class DummyRequest:
        def __init__(self):
            self.headers = DummyHeaders()
            self.url = DummyURL("/test")
            self.method = "GET"
            self.state = DummyState()
            self.app = DummyApp()

    # Import the middleware under test
    from app.middleware.sentry_middleware import sentry_middleware

    req = DummyRequest()

    async def call_next(request):
        # Simulate an internal exception that should be captured by Sentry
        raise RuntimeError("simulated-error")

    # Execute middleware
    response = await sentry_middleware(req, call_next)

    # Validate response and that sentry captured the exception
    assert response.status_code == 500
    assert events, "sentry.capture_exception was not called"
    assert "simulated-error" in events[0]
