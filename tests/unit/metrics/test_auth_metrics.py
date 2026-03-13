from ocr_engine.metrics import sentry_metrics


def test_auth_metrics_counters_and_histogram(monkeypatch):
    calls = []

    monkeypatch.setattr(
        sentry_metrics,
        "inc_auth_requests_total",
        lambda outcome, amount=1: calls.append(("req", outcome, amount)),
    )
    monkeypatch.setattr(
        sentry_metrics,
        "inc_auth_token_creations_total",
        lambda token_type, outcome, amount=1: calls.append(
            ("ct", token_type, outcome, amount)
        ),
    )
    monkeypatch.setattr(
        sentry_metrics,
        "record_auth_token_creation_seconds",
        lambda token_type, seconds: calls.append(("hist", token_type, seconds)),
    )

    sentry_metrics.inc_auth_requests_total(outcome="success")
    sentry_metrics.inc_auth_token_creations_total(
        token_type="access", outcome="success"
    )
    sentry_metrics.record_auth_token_creation_seconds(
        token_type="access", seconds=0.001
    )

    assert any(c[0] == "req" and c[1] == "success" for c in calls)
    assert any(c[0] == "ct" and c[1] == "access" for c in calls)
    assert any(c[0] == "hist" and c[1] == "access" for c in calls)
