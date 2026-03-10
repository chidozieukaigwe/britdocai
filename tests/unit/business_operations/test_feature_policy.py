import pytest

from src.business_operations.services import feature_policy as fp


def test_flags_for_known_tier_returns_copy():
    flags = fp.flags_for_tier("professional")
    assert isinstance(flags, dict)
    # Mutating returned dict should not change subsequent calls
    flags["enable_mtd_transformation"] = False
    flags2 = fp.flags_for_tier("professional")
    assert flags2["enable_mtd_transformation"] is True


def test_flags_for_unknown_tier_defaults_to_free():
    flags = fp.flags_for_tier("nonexistent-tier")
    assert flags["max_pages_per_job"] == 2
    assert flags["enable_hmrc_validation"] is False


def test_max_pages_for_tier_coerces_int():
    assert isinstance(fp.max_pages_for_tier("free"), int)
    assert fp.max_pages_for_tier("starter") == 5


from business_operations.services.feature_policy import (flags_for_tier,
                                                         max_pages_for_tier)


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
