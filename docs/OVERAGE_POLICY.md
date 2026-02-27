# Overage Policies

This document explains the overage policies used by the application for both API (API credits) and billing (document/page overages).

## API_OVERAGE_POLICY

Controls what happens when a user makes API requests beyond their allocated monthly API credits.

Values:

- `allow_overage` (default): requests beyond quota are recorded as overage and allowed to proceed. Overage amounts will be billed later according to billing policy.
- `hard_limit`: requests beyond quota are rejected with HTTP 429 Too Many Requests.

Environment variable: `API_OVERAGE_POLICY` (case-insensitive).

The application default is `allow_overage` to avoid accidental blocking when the environment variable is not set.

## BILLING_OVERAGE_POLICY

Controls how document/page overages (usage beyond the subscription's quota) are billed.

Values:

- `next_invoice` (default):
  - Overage charges are deferred and aggregated into the subscriber's next invoice (deferred billing).
- `immediate`:
  - On overage, the system attempts to create an invoice and charge the user's payment method immediately.

Environment variable: `BILLING_OVERAGE_POLICY` (case-insensitive).

The application default is `next_invoice`.

Note: The application now enforces deferred invoicing only. The `immediate` option is deprecated
and has been removed — `BILLING_OVERAGE_POLICY` is no longer honored and the system always
defers overage charges to the next invoice.

## Notes

- For deterministic tests and CI, tests explicitly set these environment variables using `monkeypatch.setenv()` where necessary.
- Production should set `API_OVERAGE_POLICY` and `BILLING_OVERAGE_POLICY` according to business requirements.
