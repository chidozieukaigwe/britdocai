"""Prometheus metrics for authentication and token flows."""
from prometheus_client import Counter, Histogram

# Authentication attempts: outcome label = success | failure
auth_requests_total = Counter(
    "auth_requests_total",
    "Total authentication attempts",
    ["outcome"],
)

# Token creation attempts, labeled by token_type (access|refresh|combined) and outcome
auth_token_creations_total = Counter(
    "auth_token_creations_total",
    "Total token creation attempts",
    ["token_type", "outcome"],
)

# Histogram for token creation latency in seconds
auth_token_creation_seconds = Histogram(
    "auth_token_creation_seconds",
    "Latency for token creation operations (seconds)",
    ["token_type"],
)
