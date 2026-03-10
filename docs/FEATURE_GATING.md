# Feature Gating

This document describes the feature-gating system implemented in the application: purpose, enforcement points, configuration, admin controls, metrics, testing, CI considerations, and developer guidance for adding new gates.

## Purpose

Feature gating restricts access to specific functionality (currently page-count based gating) based on a user's subscription tier and optional subscription metadata overrides. Gates help protect system resources, enforce billing tiers, and provide a mechanism to roll out/change behavior per-customer.

## Gate Types

- Page-count gating (current): blocks processing of documents whose page count exceeds a user's allowed `max_pages_per_document` derived from their subscription tier or subscription-level overrides.
- Future gates: user-level flags, region-based restrictions, experimental feature toggles.

## Where enforcement happens

- Orchestrator / pipeline: the main enforcement checks are implemented in the orchestrator pipeline (see orchestrator/pipeline_orchestrator.py and job manager integration). The orchestrator inspects document metadata (page count) and subscription metadata and will reject requests that exceed configured limits.
- Usage API checks: endpoints that accept documents also perform lightweight validation to avoid enqueuing jobs that will be immediately rejected.

## Configuration

- Environment variable: `INTERNAL_API_TOKEN` — protects internal/admin endpoints. In local `docker-compose.test.yml` the value defaults to `test_internal_api_token`. CI should provide this value via repo secrets (see CI section below).
- Subscription metadata field: `metadata.max_pages_per_document` — optional integer override stored on a subscription document in MongoDB.

## Admin controls

An admin/internal-only HTTP endpoint allows setting or clearing `metadata.max_pages_per_document` for a user:

- Endpoint: POST /api/v1/business/internal/subscription/metadata/max-pages
- Payload: { "user_id": "<id>", "max_pages_per_document": <int|null> }
- Protection: request must include `X-INTERNAL-TOKEN: <token>` matching `INTERNAL_API_TOKEN` OR be authenticated as a user with role ADMIN/INTERNAL when no token is configured. The handler also supports Authorization header bearer token as a fallback.
- Audit: successful changes insert a document to `billing_audit` with `action: admin_set_max_pages`.

Example curl (CI / local):

```bash
curl -X POST http://<api-host>/api/v1/business/internal/subscription/metadata/max-pages \
  -H "X-INTERNAL-TOKEN: $INTERNAL_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"user_id":"user-123","max_pages_per_document":5}'
```


## Metrics

Metrics for feature gating are now emitted to Sentry using the `sentry_sdk.metrics` API rather than being exposed on `/metrics`.

- `feature_gating_block_total` (count): emitted with attributes `tier` and `reason`.
- Tests previously scraped `/metrics`; tests have been updated to mock `ocr_engine.metrics.sentry_metrics` wrappers instead of reading Prometheus text.

Labels/attributes:

- `reason`: e.g. `page_count_exceeds_tier_limit`
- `tier`: subscription tier name (free, pro, etc.)

Recommendation: keep attributes low-cardinality (avoid user IDs or free-form strings) and use distributions for latency metrics where P95/P99 are required.

## Tests

- Unit tests: validate logic in subscription and orchestrator modules.
- E2E tests: exercise the full flow and metrics reporting. See `tests/e2e/monitoring/test_feature_gating_metrics_e2e.py` and orchestrator E2E tests under `tests/e2e/orchestrator/api/v1`.
- Test utilities: `tests/e2e/conftest.py` provides common fixtures (test clients, `sample_pdf_bytes`, and `test_mongodb_client`). Use `monkeypatch.setenv` when overriding `INTERNAL_API_TOKEN` in tests to avoid leaking changes across tests.

## CI considerations

- The GitHub Actions workflow (`.github/workflows/e2e.yml`) now injects `INTERNAL_API_TOKEN` from repo secrets into the job environment. Add the secret in GitHub: Settings → Secrets → Actions → `INTERNAL_API_TOKEN`.
- `docker-compose.test.yml` supports interpolation: `INTERNAL_API_TOKEN=${INTERNAL_API_TOKEN:-test_internal_api_token}` so CI-provided secrets are used while local runs still default to `test_internal_api_token`.
- Note: GitHub Actions does not expose secrets to workflows triggered from forks by default — design CI gating accordingly (use labels or merge gating if necessary).

## Debugging & common pitfalls

- Token mismatch in full-suite tests: do not assign `os.environ['INTERNAL_API_TOKEN']` directly in tests — it mutates the environment for the whole test-runner process and causes flakiness. Use `monkeypatch.setenv('INTERNAL_API_TOKEN', 'value')` to scope changes.
- If an admin request returns HTTP 403 in CI but not locally, verify the job environment has `INTERNAL_API_TOKEN` set and that `X-INTERNAL-TOKEN` header matches.

## Monitoring & alerts

- Create an alert for sudden increases in `feature_gating_block_total{reason="page_count_exceeds_tier_limit"}` — may indicate a pricing or migration issue.
- Dashboard ideas: blocked-by-tier over time, top users by blocks, per-tier block rates.

## Adding a new gate

1. Design the gate: define input signals (request fields, subscription metadata, rate limits).
2. Implement enforcement in the orchestrator and duplicate lightweight checks at the API boundary to fail fast.
3. Increment the `feature_gating_block_total` metric with appropriate labels on block.
4. Add admin controls if required (new metadata schema + admin endpoints) and audit entries.
5. Add unit tests + E2E tests and update the E2E workflow if tests need CI secrets.

## Audit & RBAC

- Admin endpoints must write audit records to `billing_audit`. Tests should verify audit entries exist for admin-set operations.
- Protect admin endpoints by `INTERNAL_API_TOKEN` and role checks. Add RBAC tests covering both token-based and role-based access.

## Migration notes

- If you later change how `max_pages_per_document` is stored or interpreted, provide a migration script to update existing subscriptions and include versioning in metadata.

## References

- Admin handler: `src/business_operations/api/v1/admin_billing.py` (internal-token validation and `admin_set_subscription_max_pages`).
- Orchestrator: `src/orchestrator/pipeline_orchestrator.py`, `src/orchestrator/job_manager.py` (where gates are enforced).
- Tests: `tests/e2e/monitoring/test_feature_gating_metrics_e2e.py`, `tests/e2e/orchestrator/api/v1`.

---

If you'd like, I can expand this into a short RFC or add a small migration helper script and sample Grafana dashboard JSON.
