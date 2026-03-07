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

# Primary: try AWS S3 listing/deletion first. If AWS operations fail and MC_ALIAS is set, fall back to MinIO (mc).
AWS_OK=0
aws s3 ls "${BACKUP_BUCKET}/${BACKUP_PREFIX}" >/dev/null 2>&1 || AWS_OK=$?

if [ ${AWS_OK:-0} -eq 0 ]; then
  aws s3 ls "${BACKUP_BUCKET}/${BACKUP_PREFIX}" | awk '{print $4}' | grep '^ocr_backup_' | sort -r | tail -n +$((KEEP+1)) | while read -r f; do
    if [ -n "$f" ]; then
      echo "[retention] Deleting ${f}"
      aws s3 rm "${BACKUP_BUCKET}/${BACKUP_PREFIX}${f}" || echo "[retention] aws rm failed for ${f}" 1>&2
    fi
  done
else
  if [ -n "${MC_ALIAS:-}" ]; then
    echo "[retention] AWS listing failed (status=${AWS_OK}), falling back to MinIO (mc)"
    BUCKET_NAME="${BACKUP_BUCKET#s3://}"
    mc ls "${MC_ALIAS}/${BUCKET_NAME}/${BACKUP_PREFIX}" | awk '{print $5}' | grep '^ocr_backup_' | sort -r | tail -n +$((KEEP+1)) | while read -r f; do
      if [ -n "$f" ]; then
        echo "[retention] Deleting ${f}"
        mc rm "${MC_ALIAS}/${BUCKET_NAME}/${BACKUP_PREFIX}${f}" || echo "[retention] mc rm failed for ${f}" 1>&2
      fi
    done
  else
    echo "[retention] AWS listing failed and no MC_ALIAS configured" 1>&2
    exit 3
  fi
fi

echo "[retention] Done"
