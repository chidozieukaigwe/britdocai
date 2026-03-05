# Secrets Runbook — Minimal MVP for DigitalOcean Docker

## Purpose

This runbook documents a minimal, low‑ops secrets management approach for running Docker on a DigitalOcean droplet using GitHub Actions and Docker Secrets. It is intended for an MVP: free (no new paid infra), easy to implement, and safe for production when applied carefully.

## Scope & assumptions

- You deploy Docker containers to a DigitalOcean droplet (Docker Engine, optionally Docker Swarm).
- You use GitHub Actions for CI/CD and can add repository or environment secrets.
- You want to avoid additional managed secret providers for now but keep a path to migrate.

## High-level workflow

1. Store runtime secrets in GitHub Environment Secrets (restrict access to protected branches/environments). Keep one deploy bootstrap secret (SSH key or DO API token).
2. GitHub Actions deploy job connects to the droplet via SSH and creates/updates Docker secrets using the values from GitHub Secrets.
3. `docker stack deploy` or `docker compose` uses `external: true` secrets so the image doesn't contain secrets.
4. Application reads secrets from `/run/secrets/<name>` (or falls back to env for local dev).

## Prerequisites

- DigitalOcean droplet with Docker installed. If using Swarm, ensure manager node is available.
- A `deploy` user on the droplet with SSH key-based login (CI will use private key stored in `DEPLOY_SSH_KEY`).
- GitHub repository with `Environment` configured and secrets added (e.g., `DEPLOY_SSH_KEY`, `DROPLET_HOST`, `STRIPE_SECRET`, `STRIPE_WEBHOOK_SECRET`, `DB_PASSWORD`).

## Secrets inventory (sensitive values you should store in the secret store)

- `SECRET_KEY` (app symmetric secret)
- `STRIPE_SECRET`, `STRIPE_SECRET_KEY` (Stripe API key)
- `STRIPE_WEBHOOK_SECRET` or `STRIPE_WEBHOOK_SECRETS` (webhook signing secret(s))
- `DB_PASSWORD` (application DB user password if used separately)
- `MONGODB_URI` or `MONGO_ROOT_PASSWORD` / `MONGO_ROOT_USER` (Mongo connection)
- `REDIS_PASSWORD` / `REDIS_URL` (Redis password/URL)
- `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (S3/MinIO credentials)
- `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY` (MinIO credentials)
- `SENTRY_DSN` (Sentry DSN)
- `SMTP_USERNAME`, `SMTP_PASSWORD` (email delivery)
- `INTERNAL_API_TOKEN` (internal admin API token)
- `CELERY_BROKER_URL`, `CELERY_BACKEND_URL` (Celery broker/backend connection strings)
- `DEPLOY_SSH_KEY` (private key for CI to SSH into droplet — keep rotated)

Add any other environment variables that function as secrets (API tokens, third-party keys) to this inventory and to your GitHub Environment Secrets.

## Security notes

- Limit access to GitHub Environment to only deploy actors and protected branches.
- Do not print secrets in CI logs. GitHub masks secrets but be cautious.
- Rotate the `DEPLOY_SSH_KEY` periodically and remove older keys from droplet authorized_keys.
- Use multi-secret acceptance in your app for webhook secret rotation.

## How it works (beginner-friendly)

This section explains, in simple terms, how the secrets flow works end-to-end.

- Where secrets live: secret values (Stripe keys, DB passwords, etc.) are stored in a secure place on the Docker host called Docker secrets. At runtime Docker mounts each secret into the container as a small file under `/run/secrets/<name>`.

- How the app reads them: the app uses a small helper `read_secret(name)` (see `src/ocr_engine/utils/secrets.py`) which tries to read `/run/secrets/<name>` first and, if not present (for local development), falls back to the environment variable `NAME`.

- How secrets get to the host: the CI/CD pipeline (GitHub Actions) contains a deploy job that uses the `scripts/deploy_secrets.sh` helper. That script SSHs to the droplet and runs `docker secret create` to create named secrets on the Docker host before the stack is deployed.

- How the service gets secrets: `docker stack deploy` (or `docker compose` in swarm) references secret names (declared `external: true`) so Docker mounts the secret files into the container at `/run/secrets` when the service starts.

- Local dev & tests: when running locally (without Docker secrets) `read_secret()` returns the corresponding environment variable, so developers can use `.env` files or regular env vars for convenience.

- Rotation & safety: to rotate a secret safely (example: webhook secret), add the new secret to CI/GH Secrets, deploy it as a new Docker secret, and update the app to accept both old and new secrets (the webhook handler supports a JSON array of secrets). After verification you can remove the old secret.

Why this is safer than env files

- Secrets are not baked into images or stored in container environment variables that survive image builds or can be leaked in snapshot layers.
- Docker mounts secrets read-only into running containers and the host-level secret store reduces accidental exposure.

Quick troubleshooting pointers

- On the droplet run `docker secret ls` to see created secrets.
- Check a secret value by running a temporary container that mounts it: `docker run --rm --secret stripe_secret alpine cat /run/secrets/stripe_secret`.
- Inside a running container, list `/run/secrets` and cat the file to confirm the secret is present.

## GitHub Actions integration (example)

Add a workflow `.github/workflows/deploy.yml` (example provided in repo). Key steps:

- Start `ssh-agent` and load `DEPLOY_SSH_KEY` (stored in GitHub Secrets).
- Ensure droplet reachable and known_hosts accepted.
- Create/replace Docker secrets from GitHub Secrets (uses `docker secret rm` then `docker secret create`).
- Deploy stack using `docker stack deploy` or `docker compose up -d`.

## On-droplet setup

1. Create a `deploy` user and add CI public key to `/home/deploy/.ssh/authorized_keys`.
2. Ensure `deploy` can run Docker commands (either in `docker` group or via `sudo` for deploy script).
3. Create `/srv/app` directory for stack files; secure it for the deploy user.

## Script: `scripts/deploy_secrets.sh`

The repository contains `scripts/deploy_secrets.sh` — a small helper that reads known environment variables (e.g., `STRIPE_SECRET`, `STRIPE_WEBHOOK_SECRET`, `DB_PASSWORD`) and for each present value will remove any existing Docker secret of that name on the remote host and recreate it. CI calls this script and forwards secret values via the SSH session.

## How to rotate a secret (safe path)

1. Add the new secret to GitHub Environment Secrets (e.g., `STRIPE_SECRET_NEW`).
2. Update CI workflow to create an additional docker secret name `stripe_secret_new` (or overwrite the existing one). Deploy.
3. Update application configuration to accept both `stripe_secret` and `stripe_secret_new` (or read array `stripe_webhook_secrets`).
4. After verification, remove the old secret and rotate names as needed.

## Verification checklist after deploy

- Application starts with healthy `/health` and `/services/health` endpoints.
- Billing webhook endpoint accepts signed events (use Stripe CLI to forward and trigger events).
- No logs show `SignatureVerificationError` for the accepted secret(s).
- Docker secrets on the droplet exist and are owned by swarm (check `docker secret ls`).

## Troubleshooting

- If import errors occur in container startup (ModuleNotFoundError), verify image includes app code and that container can access the expected paths. For tests, ensure `src/` is on `PYTHONPATH`.
- If Docker secret create fails with permission errors, ensure deploy user can run `docker` (maybe `sudo` required) or run the commands as root via CI SSH step.

## Appendix: Commands

- Create docker secret locally on droplet (manager):

  ```bash
  echo -n "$STRIPE_SECRET" | docker secret create stripe_secret -
  ```

- List secrets:

  ```bash
  docker secret ls
  ```

- Inspect secret content (runs on manager with a temporary container):
  ```bash
  docker run --rm --secret stripe_secret alpine cat /run/secrets/stripe_secret
  ```

## Support & migration

When you are ready to move to a managed secrets provider (Doppler, 1Password, HashiCorp Cloud), the workflow is similar: CI authenticates to provider (preferably using OIDC) and fetches secrets transiently, then writes them to Docker secrets on deploy.

## Contact

For changes to this runbook, edit this file and open a PR describing the environment and secrets you use.
