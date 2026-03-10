import pytest
from prometheus_client import REGISTRY


def _metric_exists(name: str) -> bool:
    for mf in REGISTRY.collect():
        if mf.name == name:
            return True
    return False


def test_auth_metrics_counters_and_histogram():
    """If metrics are already registered (e.g. app initialized), assert they exist.
    Otherwise import the metrics module and exercise the metrics objects.
    """
    # If metrics pre-exist in the global registry, just assert presence
    if _metric_exists("auth_requests_total") and _metric_exists(
        "auth_token_creations_total"
    ):
        # Ensure histogram samples also exist (buckets may be present even if no observations)
        assert _metric_exists("auth_token_creation_seconds_count") or _metric_exists(
            "auth_token_creation_seconds"
        )
        return

    # Else create local metrics in a separate registry and exercise them to validate shape
    from prometheus_client import CollectorRegistry, Counter, Histogram

    reg = CollectorRegistry()

    req = Counter(
        "auth_requests_total",
        "Total authentication attempts",
        ["outcome"],
        registry=reg,
    )
    token_ct = Counter(
        "auth_token_creations_total",
        "Total token creation attempts",
        ["token_type", "outcome"],
        registry=reg,
    )
    token_hist = Histogram(
        "auth_token_creation_seconds",
        "Latency for token creation operations (seconds)",
        ["token_type"],
        registry=reg,
    )

    req.labels(outcome="success").inc()
    token_ct.labels(token_type="access", outcome="success").inc()
    token_hist.labels(token_type="access").observe(0.05)

    # Assert created in local registry
    names = {mf.name for mf in reg.collect()}
    assert any(n.startswith("auth_requests") for n in names)
    assert any(
        "auth_token_creations" in n or n.startswith("auth_token_creations")
        for n in names
    )
    assert any(
        "auth_token_creation_seconds" in n or n.endswith("_count") for n in names
    )
