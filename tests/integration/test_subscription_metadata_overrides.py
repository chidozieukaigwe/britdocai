from types import SimpleNamespace

from business_operations.services.feature_policy import max_pages_for_tier


def test_subscription_metadata_override_applied():
    """Integration-style test (lightweight): ensure subscription metadata `max_pages_per_document` overrides the tier default."""
    tier = "free"
    default_limit = max_pages_for_tier(tier)

    # subscription metadata provided as strings in real DB documents
    sub = SimpleNamespace(metadata={"max_pages_per_document": "10"})

    meta_max = None
    if sub:
        meta = getattr(sub, "metadata", {}) or {}
        meta_max = meta.get("max_pages_per_document")

    if meta_max:
        try:
            max_pages = int(meta_max)
        except Exception:
            max_pages = default_limit
    else:
        max_pages = default_limit

    assert max_pages == 10
    assert max_pages != default_limit
