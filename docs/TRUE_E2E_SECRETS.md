# true_e2e: Allowed secrets and guidance

This document lists the secrets the `true_e2e` test suite requires and how to safely migrate them into the `true-e2e` GitHub Environment using `scripts/migrate_secrets_to_env.sh`.

Why a curated list?

- `true_e2e` runs real integration tests against networked services. To avoid accidentally exposing full production credentials to test runners, the migration tool restricts what it will copy into the `true-e2e` environment to a safe subset.

Allowed secrets (migrated by default when `ENV=true-e2e`)

- `SECRET_KEY` — application secret used for signing tokens/cookies (use a test value)
- `STRIPE_SECRET_KEY` — Stripe test secret key
- `STRIPE_PUBLISHABLE_KEY` — Stripe publishable key (test)
- `STRIPE_WEBHOOK_SECRET` / `STRIPE_WEBHOOK_SECRETS` — webhook signing secret(s) for tests (test values)
- `MONGODB_URI`, `MONGODB_DB`, `MONGODB_USERNAME`, `MONGODB_PASSWORD`, `MONGO_INITDB_ROOT_USERNAME`, `MONGO_INITDB_ROOT_PASSWORD` — DB connection values for test/staging DB
- `REDIS_URL`, `REDIS_PASSWORD` — Redis URL and password for test queue/cache
- `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `STORAGE_ENDPOINT_URL` — object storage access (MinIO or S3-compatible)
- `SENTRY_DSN` — optional test Sentry DSN (can be empty)
- `SMTP_USERNAME`, `SMTP_PASSWORD` — optional SMTP test credentials
- `INTERNAL_API_TOKEN` — internal admin token used by admin endpoints in tests
- `CELERY_BROKER_URL`, `CELERY_BACKEND_URL` — Celery broker/backends for workers (if used by tests)
- `APP_DOCUMENT_ENCRYPTION_KEY` — optional document encryption key for test runs

Using the migration script

- Dry-run (recommended):

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=true-e2e ./scripts/migrate_secrets_to_env.sh --dry-run
```

- To migrate a smaller explicit subset use `--only` (comma-separated):

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=true-e2e ./scripts/migrate_secrets_to_env.sh --dry-run --only=STRIPE_SECRET_KEY,REDIS_URL
```

- When ready to apply (non-dry):

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=true-e2e ./scripts/migrate_secrets_to_env.sh
```

Safety notes

- Use test-scoped credentials. Do NOT copy live production keys into `true-e2e`.
- Protect the `true-e2e` environment in GitHub (approvals or reviewers) if you want human gating before secrets are exposed to runs.
- Verify in the GitHub UI after migration: Repository → Settings → Environments → `true-e2e` → Secrets.
