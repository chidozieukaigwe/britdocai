#!/usr/bin/env bash
set -euo pipefail

# Guarded staging deploy script using a single SSH invocation with safe env substitution.
# Usage: DEPLOY_SSH_TARGET=user@host DEPLOY_DIR=/srv/britdocai ./scripts/deploy_to_staging.sh <image>
#
# The script passes `IMAGE` and `DEPLOY_DIR` into the remote shell via `env` so the
# remote heredoc receives them as normal shell variables without local expansion.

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

# Single SSH invocation — pass IMAGE and DEPLOY_DIR via env to avoid local expansion.
ssh -o StrictHostKeyChecking=no "${DEPLOY_SSH_TARGET}" env IMAGE="${IMAGE}" DEPLOY_DIR="${DEPLOY_DIR}" bash -s <<'REMOTE'
set -euo pipefail

# Remote context: IMAGE and DEPLOY_DIR are provided via env by the caller.
echo "Remote: deploying ${IMAGE} to ${DEPLOY_DIR}"

mkdir -p "$DEPLOY_DIR"
cd "$DEPLOY_DIR"

# backup existing .env if present
if [ -f .env ]; then
  TS=$(date -u +%Y%m%dT%H%M%SZ)
  cp .env ".env.bak.${TS}"
  echo "Backed up .env to .env.bak.${TS}"
fi

# write or replace IMAGE in .env (portable sed handling)
if grep -q '^IMAGE=' .env 2>/dev/null; then
  if sed --version >/dev/null 2>&1; then
    sed -i -e "s|^IMAGE=.*|IMAGE=${IMAGE}|" .env
  else
    # BSD sed (macOS) fallback
    sed -i '' -e "s|^IMAGE=.*|IMAGE=${IMAGE}|" .env
  fi
else
  echo "IMAGE=${IMAGE}" >> .env
fi

# pull image and restart via docker-compose if available
docker pull "${IMAGE}" || true
if command -v docker-compose >/dev/null 2>&1; then
  docker-compose pull || true
  docker-compose up -d
else
  docker ps -q --filter "name=britdocai" | xargs -r docker stop || true
  docker rm -f britdocai || true
  docker run -d --name britdocai --restart=unless-stopped -e ENV=production -p 80:80 "${IMAGE}"
fi

# simple health-check
sleep 5
curl -fsS --max-time 10 http://localhost/health
echo "Remote health check passed"
REMOTE

echo "Remote deploy completed"
exit 0
