from prometheus_client import REGISTRY

from ocr_engine.metrics import feature_gating


def test_feature_gating_counter_increments():
    # Prometheus client exposes the counter value under the '<name>_total' sample
    # Use the metric object's label child to read value directly (more reliable in tests)
    metric_child = feature_gating.feature_gating_block_total.labels(
        tier="free", reason="page_count_exceeds_tier_limit"
    )

    before = (
        float(getattr(metric_child, "_value").get())
        if getattr(metric_child, "_value", None) is not None
        else 0.0
    )

    # Increment via the public metric object
    metric_child.inc()

    after = float(getattr(metric_child, "_value").get())
    assert after == before + 1.0
