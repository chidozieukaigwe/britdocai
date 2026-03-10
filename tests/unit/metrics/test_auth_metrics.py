from ocr_engine.metrics import auth_metrics


def _value_of(label_child, attr_name="_value"):
    val = getattr(label_child, attr_name, None)
    if val is None:
        return 0.0
    # prometheus_client uses a Gauge/Counter internal value object with .get()
    return float(val.get())


def test_auth_metrics_counters_and_histogram():
    # auth_requests_total
    child = auth_metrics.auth_requests_total.labels(outcome="success")
    before = _value_of(child)
    child.inc()
    after = _value_of(child)
    assert after == before + 1.0

    # auth_token_creations_total
    tchild = auth_metrics.auth_token_creations_total.labels(
        token_type="access", outcome="success"
    )
    before_t = _value_of(tchild)
    tchild.inc()
    after_t = _value_of(tchild)
    assert after_t == before_t + 1.0

    # Histogram: check count by scraping the generated metrics (more reliable)
    import re

    from prometheus_client import generate_latest

    def _get_hist_count():
        txt = generate_latest().decode("utf-8")
        m = re.search(
            r'auth_token_creation_seconds_count\{token_type="access"\}\s+([0-9]+(?:\.[0-9]+)?)',
            txt,
        )
        return float(m.group(1)) if m else 0.0

    before_count = _get_hist_count()
    h = auth_metrics.auth_token_creation_seconds.labels("access")
    h.observe(0.001)
    after_count = _get_hist_count()
    assert after_count == before_count + 1.0
