# test_data.py
"""Test data for UK invoice validator tests."""

VALID_VAT_NUMBERS = [
    "GB100000034",  # Passes checksum
    "GB100000042",  # Passes checksum
    "GB100000069",  # Passes checksum
    "GB999999973",  # Test number
    "GB999999981",  # Test number
]

INVALID_VAT_NUMBERS = [
    "GB123456789",  # Fails checksum
    "GB987654321",  # Fails checksum
    "GB12345",      # Too short
    "GBABCDEFGHI",  # Letters
    "US123456789",  # Wrong country
]