#!/usr/bin/env bash
set -euo pipefail

# Retention script: keep the most recent N backups in the bucket/prefix and delete older
# Environment:
# - BACKUP_BUCKET (e.g. s3://my-bucket/backups)
# - BACKUP_PREFIX (optional)
# - KEEP (number of recent backups to keep, default 14)

if [ -z "${BACKUP_BUCKET:-}" ]; then
  echo "BACKUP_BUCKET is not set" 1>&2
  exit 2
fi

BACKUP_PREFIX="${BACKUP_PREFIX:-}"
if [ -n "$BACKUP_PREFIX" ]; then
  BACKUP_PREFIX="$(echo "$BACKUP_PREFIX" | sed 's#^/*##; s#/*$##')/"
fi

KEEP="${KEEP:-14}"

echo "[retention] Keeping ${KEEP} most recent backups in ${BACKUP_BUCKET}/${BACKUP_PREFIX}"

# List objects, sort by key (timestamps are embedded so lexicographic sort works), delete older
aws s3 ls "${BACKUP_BUCKET}/${BACKUP_PREFIX}" | awk '{print $4}' | grep '^ocr_backup_' | sort -r | tail -n +$((KEEP+1)) | while read -r f; do
  if [ -n "$f" ]; then
    echo "[retention] Deleting ${f}"
    aws s3 rm "${BACKUP_BUCKET}/${BACKUP_PREFIX}${f}"
  fi
done

echo "[retention] Done"
