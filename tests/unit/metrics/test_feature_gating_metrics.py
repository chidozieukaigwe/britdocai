from ocr_engine.metrics import sentry_metrics


def test_feature_gating_counter_increments(monkeypatch):
    calls = []

    def _fake_inc(tier, reason, amount=1):
        calls.append((tier, reason, amount))

    monkeypatch.setattr(sentry_metrics, "inc_feature_gating_block", _fake_inc)

    sentry_metrics.inc_feature_gating_block(
        tier="free", reason="page_count_exceeds_tier_limit"
    )

    assert calls == [("free", "page_count_exceeds_tier_limit", 1)]
