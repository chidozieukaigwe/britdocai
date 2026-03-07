#!/usr/bin/env bash
set -euo pipefail

# Simple MongoDB logical backup script using mongodump -> gzip -> S3
# Environment variables required:
# - MONGODB_URI: MongoDB connection URI (mongodb+srv://... or mongodb://...)
# - BACKUP_BUCKET: S3 URL prefix (e.g. s3://my-bucket/backups)
# Optional:
# - BACKUP_PREFIX: prefix inside bucket (default: none)
# - AWS CLI must be configured or env AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY set
# - RETENTION_KEEP: if set, calls retention script after upload

TS="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="ocr_backup_${TS}.gz"
LOCAL_DIR="/tmp"
LOCAL_PATH="${LOCAL_DIR}/${FILE}"

if [ -z "${MONGODB_URI:-}" ]; then
  echo "MONGODB_URI is not set" 1>&2
  exit 2
fi
if [ -z "${BACKUP_BUCKET:-}" ]; then
  echo "BACKUP_BUCKET is not set" 1>&2
  exit 2
fi

BACKUP_PREFIX="${BACKUP_PREFIX:-}"
if [ -n "$BACKUP_PREFIX" ]; then
  # ensure no leading/trailing slash
  BACKUP_PREFIX="$(echo "$BACKUP_PREFIX" | sed 's#^/*##; s#/*$##')/"
fi

echo "[backup] Starting backup: ${FILE}"

# Create directory
mkdir -p "${LOCAL_DIR}"

# Run mongodump to archive (gzipped)
mongodump --uri="${MONGODB_URI}" --archive="${LOCAL_PATH}" --gzip

echo "[backup] Uploading ${LOCAL_PATH} -> ${BACKUP_BUCKET}/${BACKUP_PREFIX}${FILE}"

# Primary: try AWS S3. If that fails and MC_ALIAS is set, fall back to MinIO (mc).
UP_STAT=1
aws s3 cp "${LOCAL_PATH}" "${BACKUP_BUCKET}/${BACKUP_PREFIX}${FILE}" || UP_STAT=$?

if [ ${UP_STAT:-1} -ne 0 ]; then
  if [ -n "${MC_ALIAS:-}" ]; then
    echo "[backup] AWS upload failed (status=${UP_STAT}), attempting MinIO via mc"
    # Normalize bucket name if s3:// prefix provided
    BUCKET_NAME="${BACKUP_BUCKET#s3://}"
    mc cp "${LOCAL_PATH}" "${MC_ALIAS}/${BUCKET_NAME}/${BACKUP_PREFIX}${FILE}"
    UP_STAT=$?
  else
    echo "[backup] AWS upload failed and no MinIO alias configured" 1>&2
  fi
fi

if [ ${UP_STAT:-1} -ne 0 ]; then
  echo "[backup] Upload failed" 1>&2
  rm -f "${LOCAL_PATH}"
  exit 3
fi

echo "[backup] Upload successful, removing local file"
rm -f "${LOCAL_PATH}"

# Optional: run retention
if [ -n "${RETENTION_KEEP:-}" ]; then
  echo "[backup] Running retention (keep=${RETENTION_KEEP})"
  "$(dirname "$0")/mongo_retention.sh" || echo "[backup] retention script failed" 1>&2
fi

echo "[backup] Completed: ${FILE}"
