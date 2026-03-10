import json
import os

from business_operations.models.subscription_models import (
    DEFAULT_TIER_MAP,
    load_tier_map_from_env,
)


def test_load_tier_map_default():
    # Ensure default returned when env not set
    os.environ.pop("RATE_LIMIT_TIER_MAP", None)
    out = load_tier_map_from_env()
    assert isinstance(out, dict)
    assert out == DEFAULT_TIER_MAP


def test_load_tier_map_from_env_valid():
    data = {"free": 10, "starter": 200}
    os.environ["RATE_LIMIT_TIER_MAP"] = json.dumps(data)
    out = load_tier_map_from_env()
    assert out["free"] == 10
    assert out["starter"] == 200


def test_load_tier_map_from_env_invalid():
    os.environ["RATE_LIMIT_TIER_MAP"] = "not-a-json"
    out = load_tier_map_from_env()
    assert out == DEFAULT_TIER_MAP
