#!/usr/bin/env bash
# Deploy secrets helper: creates/updates Docker secrets on remote droplet via SSH
# Usage: CI job exports secrets as env vars and calls this script, which will
# push them to the droplet at $DEPLOY_SSH_TARGET (e.g. deploy@host).

set -euo pipefail

if [ -z "${DEPLOY_SSH_TARGET:-}" ]; then
  echo "DEPLOY_SSH_TARGET not set. Example: deploy@1.2.3.4" >&2
  exit 2
fi

SSH_OPTS="-o StrictHostKeyChecking=no"

# List of known secret env var names and the target docker secret names
declare -A SECRETS_MAP=(
  [STRIPE_SECRET]=stripe_secret
  [STRIPE_WEBHOOK_SECRET]=stripe_webhook_secrets
  [DB_PASSWORD]=db_password
  [MINIO_ACCESS_KEY]=minio_access_key
  [MINIO_SECRET_KEY]=minio_secret_key
)

echo "Creating/updating docker secrets on ${DEPLOY_SSH_TARGET}"

for envvar in "${!SECRETS_MAP[@]}"; do
  secret_name=${SECRETS_MAP[$envvar]}
  if [ -n "${!envvar:-}" ]; then
    echo "Updating secret: ${secret_name}"
    # Remove existing secret (ignore error) then create from stdin
    ssh $SSH_OPTS "$DEPLOY_SSH_TARGET" "docker secret rm ${secret_name} 2>/dev/null || true" || true
    # Create secret by piping value to docker secret create
    echo -n "${!envvar}" | ssh $SSH_OPTS "$DEPLOY_SSH_TARGET" docker secret create ${secret_name} - >/dev/null
  else
    echo "Env var ${envvar} not set — skipping ${secret_name}"
  fi
done

echo "Secrets push complete."
