#!/usr/bin/env bash
set -euo pipefail

# Migrate secrets from local env or interactive input into a GitHub Environment
# Requires: `gh` CLI logged in and having permission to set environment secrets.
# Usage:
#   GH_OWNER=my-org GH_REPO=britdocai ENV=production ./scripts/migrate_secrets_to_env.sh
# Or export secrets as env vars before running.

OWNER=${GH_OWNER:-${1:-}}
REPO=${GH_REPO:-${2:-}}
ENV_NAME=${ENV:-${3:-production}}

if [ -z "$OWNER" ] || [ -z "$REPO" ]; then
  echo "Usage: GH_OWNER=<owner> GH_REPO=<repo> ENV=<env> $0" 1>&2
  exit 2
fi

echo "Migrating secrets to environment '${ENV_NAME}' for ${OWNER}/${REPO}"

# List of secrets to migrate (adjust as needed)
SECRETS=(
  SECRET_KEY
  STRIPE_SECRET
  STRIPE_SECRET_KEY
  STRIPE_WEBHOOK_SECRET
  STRIPE_WEBHOOK_SECRETS
  DB_PASSWORD
  MONGODB_URI
  MONGO_ROOT_PASSWORD
  MONGO_ROOT_USER
  REDIS_PASSWORD
  REDIS_URL
  AWS_ACCESS_KEY_ID
  AWS_SECRET_ACCESS_KEY
  MINIO_ACCESS_KEY
  MINIO_SECRET_KEY
  SENTRY_DSN
  SMTP_USERNAME
  SMTP_PASSWORD
  INTERNAL_API_TOKEN
  DEPLOY_SSH_KEY
  CELERY_BROKER_URL
  CELERY_BACKEND_URL
)

for name in "${SECRETS[@]}"; do
  # Value can be provided in environment before running script
  val="${!name:-}"
  if [ -z "$val" ]; then
    echo "Secret '$name' not set in environment. Enter value (or leave empty to skip):"
    read -r -s input
    echo
    val="$input"
  fi

  if [ -n "$val" ]; then
    echo "Setting environment secret: $name"
    # Use gh CLI to set environment secret scoped to repo
    # gh secret set supports --env <environment>
    echo "$val" | gh secret set "$name" --env "$ENV_NAME" --repo "$OWNER/$REPO" --body -
  else
    echo "Skipping $name"
  fi
done

echo "Migration complete. Verify secrets in GitHub repository settings -> Environments -> $ENV_NAME -> Secrets"
