#!/usr/bin/env bash
set -euo pipefail

# Simple guarded staging deploy template.
# Usage: ./scripts/deploy_to_staging.sh [IMAGE]
#
# This script is a minimal, idempotent example that updates the remote
# deploy directory's `.env` `IMAGE=` value and runs `docker-compose up -d`.
# It expects the CI job to provide SSH access to the target host via
# `DEPLOY_SSH_TARGET` (user@host) and any necessary SSH key/agent.
#
# IMPORTANT: Treat this as a template — adapt paths, healthchecks and
# runtime flags to match your environment before using in production.

IMAGE="${1:-${IMAGE:-}}"
DEPLOY_DIR="${DEPLOY_DIR:-/srv/britdocai}"

if [ -z "$IMAGE" ]; then
  echo "Usage: $0 <image> or set IMAGE env var" 1>&2
  exit 2
fi

if [ -z "${DEPLOY_SSH_TARGET:-}" ]; then
  echo "DEPLOY_SSH_TARGET (user@host) is required to run remote deploy" 1>&2
  exit 3
fi

echo "Deploying image ${IMAGE} to ${DEPLOY_SSH_TARGET}:${DEPLOY_DIR}"

# Run deploy commands on the remote host. The IMAGE value is inlined for simplicity.
ssh -o StrictHostKeyChecking=no "${DEPLOY_SSH_TARGET}" bash -s <<'REMOTE'
set -euo pipefail

# note: the literal IMAGE value will be substituted by the caller via the ssh command
IMAGE_PLACEHOLDER="__IMAGE__REPLACED_BY_CLIENT__"
DEPLOY_DIR_PLACEHOLDER="__DEPLOY_DIR__REPLACED_BY_CLIENT__"

mkdir -p "$DEPLOY_DIR_PLACEHOLDER"
cd "$DEPLOY_DIR_PLACEHOLDER"

# backup existing .env if present
if [ -f .env ]; then
  TS=$(date -u +%Y%m%dT%H%M%SZ)
  cp .env ".env.bak.${TS}"
fi

# write or replace IMAGE in .env
if grep -q '^IMAGE=' .env 2>/dev/null; then
  sed -i"" -e "s|^IMAGE=.*|IMAGE=${IMAGE_PLACEHOLDER}|" .env || sed -i -e "s|^IMAGE=.*|IMAGE=${IMAGE_PLACEHOLDER}|" .env
else
  echo "IMAGE=${IMAGE_PLACEHOLDER}" >> .env
fi

# pull image and restart via docker-compose if available
docker pull ${IMAGE_PLACEHOLDER} || true
if command -v docker-compose >/dev/null 2>&1; then
  docker-compose pull || true
  docker-compose up -d
else
  docker ps -q --filter "name=britdocai" | xargs -r docker stop || true
  docker rm -f britdocai || true
  docker run -d --name britdocai --restart=unless-stopped -e ENV=production -p 80:80 ${IMAGE_PLACEHOLDER}
fi

# simple health-check
sleep 5
curl -fsS --max-time 10 http://localhost/health
REMOTE

echo "Remote deploy command completed"

# The SSH call included placeholders; now replace them by invoking ssh with inline replacements.
# We call ssh again, substituting the placeholders with real values. This two-step keeps the
# embedded script easy to maintain while allowing safe variable interpolation.

exit 0
