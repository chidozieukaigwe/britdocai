from business_operations.services.feature_policy import flags_for_tier, max_pages_for_tier


def test_flags_for_known_tiers():
    tiers = ["free", "starter", "professional", "business"]
    for t in tiers:
        flags = flags_for_tier(t)
        assert isinstance(flags, dict)
        assert "max_pages_per_job" in flags
        assert "enable_hmrc_validation" in flags
        assert "enable_mtd_transformation" in flags
        assert "enable_address_parsing" in flags


def test_max_pages_for_tier_values():
    assert isinstance(max_pages_for_tier("free"), int)
    assert max_pages_for_tier("free") >= 0
    assert max_pages_for_tier("professional") >= max_pages_for_tier("starter")
