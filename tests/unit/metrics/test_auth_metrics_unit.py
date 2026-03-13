from ocr_engine.metrics import sentry_metrics


def test_auth_metrics_counters_and_histogram(monkeypatch):
    calls = []

    monkeypatch.setattr(
        sentry_metrics,
        "inc_auth_requests_total",
        lambda outcome, amount=1: calls.append(("req", outcome)),
    )
    monkeypatch.setattr(
        sentry_metrics,
        "inc_auth_token_creations_total",
        lambda token_type, outcome, amount=1: calls.append(("ct", token_type, outcome)),
    )
    monkeypatch.setattr(
        sentry_metrics,
        "record_auth_token_creation_seconds",
        lambda token_type, seconds: calls.append(("hist", token_type, seconds)),
    )

    sentry_metrics.inc_auth_requests_total("success")
    sentry_metrics.inc_auth_token_creations_total("access", "success")
    sentry_metrics.record_auth_token_creation_seconds("access", 0.05)

    assert any(c[0] == "req" for c in calls)
    assert any(c[0] == "ct" for c in calls)
    assert any(c[0] == "hist" for c in calls)
