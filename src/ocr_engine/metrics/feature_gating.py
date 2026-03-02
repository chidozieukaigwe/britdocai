from prometheus_client import Counter


# Counter for documents blocked by feature gating.
# Labels: tier, reason
feature_gating_block_total = Counter(
    "feature_gating_block_total",
    "Count of documents blocked by feature gating",
    ["tier", "reason"],
)
