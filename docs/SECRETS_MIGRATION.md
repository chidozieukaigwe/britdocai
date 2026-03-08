# Secrets migration (migrate_secrets_to_env.sh)

Purpose

- Move repository-local `.env` values into a GitHub Environment (for example `production`) so CI deploy jobs can consume them securely.

Script

- `scripts/migrate_secrets_to_env.sh` — reads `./.env` (or exported env vars), performs sensible name fallbacks, supports `--dry-run`, and can authenticate `gh` non-interactively using `GITHUB_TOKEN` found in `.env`.

Where this fits in the deploy flow

1. Prepare your production `.env` locally (do not commit this file).
2. Migrate the values into the GitHub `production` environment using the script below.
3. CI deploy jobs (see `.github/workflows/ci-deploy.yml`) will then use those environment-scoped secrets when running `deploy_secrets` and `deploy`.

Prerequisites

- Install GitHub CLI (`gh`) and ensure you have repository admin permissions.
- Populate repository root `.env` with the secret values you want migrated.
- Option A: set `GITHUB_TOKEN` in `.env` so the script can authenticate non-interactively. Option B: run `gh auth login` interactively before running the script.

Safe workflow (recommended)

1. Verify `.env` locally contains the values you intend to migrate (it's OK if some are missing; the script will skip them).
2. Run a dry-run to confirm what will be created (no changes):

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=production ./scripts/migrate_secrets_to_env.sh --dry-run
```

3. When satisfied, run the real migration:

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=production ./scripts/migrate_secrets_to_env.sh
```

Verification & follow-up

- Check the GitHub UI: Repository -> Settings -> Environments -> `production` -> Secrets.
- Rotate any long-lived test secrets after migration.
- Protect the `production` environment with approvals or reviewers if you require human gating prior to deploys receiving secrets.

Notes & safety

- The script will skip secrets that are not present in `.env`. Populate `.env` and use `--dry-run` until you are satisfied.
- Do not commit real secrets.
- The CI workflow `.github/workflows/ci-deploy.yml` is the source-of-truth for names the deploy expects; ensure your `.env` maps to those names. The migration script includes fallbacks (for example `MONGODB_PASSWORD` -> `DB_PASSWORD`).
