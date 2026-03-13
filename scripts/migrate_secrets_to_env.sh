#!/usr/bin/env bash
set -euo pipefail

# Migrate secrets from local env or interactive input into a GitHub Environment
# Requires: `gh` CLI logged in and having permission to set environment secrets.
# Usage:
#   GH_OWNER=my-org GH_REPO=britdocai ENV=production ./scripts/migrate_secrets_to_env.sh
# Or export secrets as env vars before running.


DRY_RUN=0
ONLY_LIST=""

# Parse arguments and flags without arrays for POSIX safety.
POS1=""; POS2=""; POS3=""; ARG_N=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --only=*)
      ONLY_LIST="${1#--only=}"
      shift
      ;;
    --only)
      shift
      ONLY_LIST="$1"
      shift
      ;;
    --)
      shift
      break
      ;;
    *)
      ARG_N=$((ARG_N + 1))
      case "$ARG_N" in
        1) POS1="$1" ;;
        2) POS2="$1" ;;
        3) POS3="$1" ;;
      esac
      shift
      ;;
  esac
done

OWNER=${GH_OWNER:-${POS1:-}}
REPO=${GH_REPO:-${POS2:-}}
ENV_NAME=${ENV:-${POS3:-production}}

if [ -z "$OWNER" ] || [ -z "$REPO" ]; then
  echo "Usage: GH_OWNER=<owner> GH_REPO=<repo> ENV=<env> $0 [--dry-run]" 1>&2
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
  SENTRY_API_TOKEN
  SENTRY_ORG_SLUG
  SENTRY_PROJECT_SLUG
  SENTRY_RELEASE
  SENTRY_ENVIRONMENT
  SENTRY_TRACES_SAMPLE_RATE
  SENTRY_DEBUG
  METRICS_AUTH_TOKEN
  SMTP_USERNAME
  SMTP_PASSWORD
  INTERNAL_API_TOKEN
  DEPLOY_SSH_KEY
  DEPLOY_SSH_TARGET
  SERVER_HOST
  SERVER_USERNAME
  SERVER_SSH_KEY
  SERVER_SSH_PORT
  GITHUB_TOKEN
  DEPLOY_DIR
  CELERY_BROKER_URL
  CELERY_BACKEND_URL
)

# If migrating into the `true-e2e` environment, restrict to a safe allowed list
if [ "${ENV_NAME:-}" = "true-e2e" ]; then
  echo "Environment is 'true-e2e' — restricting migrated secrets to a safe subset"
  ALLOWED=(
    SECRET_KEY
    STRIPE_SECRET_KEY
    STRIPE_PUBLISHABLE_KEY
    STRIPE_WEBHOOK_SECRET
    STRIPE_WEBHOOK_SECRETS
    MONGODB_URI
    MONGODB_DB
    MONGODB_USERNAME
    MONGODB_PASSWORD
    MONGO_INITDB_ROOT_USERNAME
    MONGO_INITDB_ROOT_PASSWORD
    REDIS_URL
    REDIS_PASSWORD
    AWS_ACCESS_KEY_ID
    AWS_SECRET_ACCESS_KEY
    MINIO_ROOT_USER
    MINIO_ROOT_PASSWORD
    STORAGE_ENDPOINT_URL
    SENTRY_DSN
    SENTRY_API_TOKEN
    SENTRY_ORG_SLUG
    SENTRY_PROJECT_SLUG
    SENTRY_RELEASE
    SENTRY_ENVIRONMENT
    SENTRY_TRACES_SAMPLE_RATE
    SENTRY_DEBUG
    METRICS_AUTH_TOKEN
    SMTP_USERNAME
    SMTP_PASSWORD
    INTERNAL_API_TOKEN
    CELERY_BROKER_URL
    CELERY_BACKEND_URL
    APP_DOCUMENT_ENCRYPTION_KEY
  )

  # Intersect SECRETS with ALLOWED
  NEW_SECRETS=()
  for s in "${SECRETS[@]}"; do
    for a in "${ALLOWED[@]}"; do
      if [ "$s" = "$a" ]; then
        NEW_SECRETS+=("$s")
        break
      fi
    done
  done

  SECRETS=("${NEW_SECRETS[@]}")
  echo "Secrets to be migrated to true-e2e: ${SECRETS[*]}"
fi

# If ONLY_LIST is provided, restrict to that explicit subset (comma-separated)
if [ -n "${ONLY_LIST:-}" ]; then
  IFS=',' read -r -a ONLY_ARR <<< "$ONLY_LIST"
  FILTERED=()
  for want in "${ONLY_ARR[@]}"; do
    want_trimmed=$(echo "$want" | xargs)
    for s in "${SECRETS[@]}"; do
      if [ "$s" = "$want_trimmed" ]; then
        FILTERED+=("$s")
        break
      fi
    done
  done
  SECRETS=("${FILTERED[@]}")
  echo "Applying --only filter; secrets to migrate: ${SECRETS[*]}"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/.env}"

if [ -f "$ENV_FILE" ]; then
  echo "Loading variables from $ENV_FILE"
  # shellcheck disable=SC1090
  set -o allexport
  # shellcheck source=/dev/null
  source "$ENV_FILE"
  set +o allexport
fi

# Ensure gh CLI available
if ! command -v gh >/dev/null 2>&1; then
  echo "gh CLI is required but not found in PATH. Install it or run gh auth login manually." 1>&2
  exit 3
fi

# If not authenticated, try to authenticate non-interactively using GITHUB_TOKEN from env/.env
if ! gh auth status >/dev/null 2>&1; then
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    echo "Authenticating gh CLI using GITHUB_TOKEN from $ENV_FILE"
    printf '%s' "$GITHUB_TOKEN" | gh auth login --with-token >/dev/null 2>&1 || {
      echo "gh auth login failed with provided GITHUB_TOKEN" 1>&2
      exit 4
    }
  else
    echo "gh CLI not authenticated. Run 'gh auth login' or set GITHUB_TOKEN in $ENV_FILE" 1>&2
    exit 5
  fi
fi

mask() {
  local v="$1"
  if [ -z "$v" ]; then
    printf '%s' "(empty)"
    return
  fi
  local len=${#v}
  if [ "$len" -le 8 ]; then
    printf '%s' "$v"
  else
    printf '%s' "%s****%s" "${v:0:4}" "" "${v: -4}"
  fi
}

find_value_for() {
  local key="$1"
  local val
  val="${!key:-}"
  if [ -n "$val" ]; then
    printf '%s' "$val"
    return 0
  fi

  local candidates
  case "$key" in
    DB_PASSWORD)
      candidates=("MONGODB_PASSWORD" "MONGO_ROOT_PASSWORD" "MONGO_INITDB_ROOT_PASSWORD")
      ;;
    MONGODB_URI)
      candidates=("MONGODB_URI" "MONGO_URL" "DATABASE_URL")
      ;;
    MONGO_ROOT_PASSWORD)
      candidates=("MONGO_INITDB_ROOT_PASSWORD" "MONGODB_PASSWORD")
      ;;
    MONGO_ROOT_USER)
      candidates=("MONGO_INITDB_ROOT_USERNAME" "MONGODB_USERNAME")
      ;;
    REDIS_PASSWORD)
      candidates=("REDIS_PASSWORD" "REDIS_URL")
      ;;
    AWS_ACCESS_KEY_ID)
      candidates=("AWS_ACCESS_KEY_ID" "MINIO_ACCESS_KEY" "MINIO_ROOT_USER")
      ;;
    AWS_SECRET_ACCESS_KEY)
      candidates=("AWS_SECRET_ACCESS_KEY" "MINIO_SECRET_KEY" "MINIO_ROOT_PASSWORD")
      ;;
    MINIO_ACCESS_KEY)
      candidates=("MINIO_ROOT_USER" "AWS_ACCESS_KEY_ID")
      ;;
    MINIO_SECRET_KEY)
      candidates=("MINIO_ROOT_PASSWORD" "AWS_SECRET_ACCESS_KEY")
      ;;
    STRIPE_SECRET|STRIPE_SECRET_KEY)
      candidates=("STRIPE_SECRET_KEY" "STRIPE_SECRET")
      ;;
    STRIPE_WEBHOOK_SECRET|STRIPE_WEBHOOK_SECRETS)
      candidates=("STRIPE_WEBHOOK_SECRET" "STRIPE_WEBHOOK_SECRETS")
      ;;
    *)
      candidates=("$key")
      ;;
  esac

  for c in "${candidates[@]}"; do
    val="${!c:-}"
    if [ -n "$val" ]; then
      printf '%s' "$val"
      return 0
    fi
  done

  if [ -f "$ENV_FILE" ]; then
    val=$(grep -m1 -E "^${key}=" "$ENV_FILE" || true)
    if [ -n "$val" ]; then
      val="${val#*=}"
      val="${val%\"}"
      val="${val#\"}"
      printf '%s' "$val"
      return 0
    fi
  fi

  return 1
}

FOUND=0
for name in "${SECRETS[@]}"; do
  val="$(find_value_for "$name" || true)"
  if [ -n "$val" ]; then
    FOUND=1
    if [ "$DRY_RUN" -eq 1 ]; then
      echo "[dry-run] would set $name => $(mask "$val")"
    else
      echo "Setting environment secret: $name"
      echo "$val" | gh secret set "$name" --env "$ENV_NAME" --repo "$OWNER/$REPO" --body -
    fi
  else
    if [ "$DRY_RUN" -eq 1 ]; then
      echo "[dry-run] not found: $name"
    else
      echo "Skipping $name"
    fi
  fi
done

if [ "$DRY_RUN" -eq 1 ]; then
  if [ "$FOUND" -eq 1 ]; then
    echo "Dry run complete — no secrets were set. Re-run without --dry-run to apply changes."
  else
    echo "Dry run complete — no matching secrets found in environment or .env."
  fi
  exit 0
fi

echo "Migration complete. Verify secrets in GitHub repository settings -> Environments -> $ENV_NAME -> Secrets"
