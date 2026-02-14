API Credits / Admin Top-up

This document describes the API credits feature, admin top-up endpoint, and how to configure internal tokens for hardening.

Overview

- Users have `monthly_api_credits` as part of their subscription. These credits are consumed by protected API routes (middleware enforces). Overages are recorded and billed according to billing policy.

Key endpoints

- GET /api/v1/business/usage/api-credits
  - Returns the current user's API credits summary: monthly_api_credits, current_usage, remaining, billing_cycle.

- POST /api/v1/business/internal/credits/topup
  - Admin-only endpoint to add credits to a user's subscription.
  - Request body: { "user_id": "<user-id>", "credits": <int> }
  - Returns: { "status": "ok", "user_id": "<user-id>", "added_credits": <int> }
  - The endpoint records an audit entry in `billing_audit` collection for traceability.

Security / Hardening

- The admin endpoints are role-restricted (requires ADMIN or INTERNAL role).
- Additional hardening: set the `INTERNAL_API_TOKEN` environment variable to require a matching `X-INTERNAL-TOKEN` header on calls to internal endpoints.
  - Example: export INTERNAL_API_TOKEN=supersecret
  - The `admin_billing` endpoints will return 403 if `INTERNAL_API_TOKEN` is set and the header is missing or incorrect.

Environment variables

- `INTERNAL_API_TOKEN` (optional): If set, internal admin endpoints require `X-INTERNAL-TOKEN` header with this value.
- `API_OVERAGE_POLICY` (allow_overage|hard_limit): Controls whether API calls beyond quota are recorded as overage or blocked.
- `BILLING_ENABLED` (true|false): If true, billing flows that generate invoices/charge will be executed.

Developer notes

- The middleware `app/middleware/auth_middleware.py` decodes JWTs and sets `request.state.current_user`. In production, prefer route-level dependency-based verification (see docs) or stricter middleware that refuses invalid tokens.
- Admin endpoints live under `/api/v1/business/internal/...`. If the admin router cannot be imported at module import time, the public router registers lazy proxy endpoints that import and delegate at runtime. This keeps startup robust for tests.

Testing

- Unit tests for admin top-up behavior live in `tests/unit/business_operations/test_admin_billing_auth.py`.
- E2E tests cover admin top-up under `tests/e2e/business/test_admin_topup_e2e.py`.

Operational guidance

- Do not expose `INTERNAL_API_TOKEN` to client-side code. Keep it in backend environment config or secrets manager.
- For production, prefer service-to-service auth (mTLS, vault-signed tokens) rather than a single static token.


