from typing import Dict

# Canonical tier map. Adjust values here to change global defaults.
_TIER_FEATURE_MAP: Dict[str, Dict] = {
    "free": {
        "max_pages_per_job": 2,
        "enable_hmrc_validation": False,
        "enable_mtd_transformation": False,
        "enable_address_parsing": False,
    },
    "starter": {
        "max_pages_per_job": 5,
        "enable_hmrc_validation": True,
        "enable_mtd_transformation": False,
        "enable_address_parsing": False,
    },
    "professional": {
        "max_pages_per_job": 50,
        "enable_hmrc_validation": True,
        "enable_mtd_transformation": True,
        "enable_address_parsing": True,
    },
    "business": {
        "max_pages_per_job": 1000,
        "enable_hmrc_validation": True,
        "enable_mtd_transformation": True,
        "enable_address_parsing": True,
    },
}


def flags_for_tier(tier: str) -> Dict:
    """Return a copy of the feature flags for `tier`. Defaults to `free` map."""
    return _TIER_FEATURE_MAP.get(tier, _TIER_FEATURE_MAP["free"]).copy()


def max_pages_for_tier(tier: str) -> int:
    """Return the configured max pages per job for `tier` as an int."""
    return int(flags_for_tier(tier)["max_pages_per_job"])
