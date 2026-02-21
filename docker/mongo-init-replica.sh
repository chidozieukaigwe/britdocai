#!/usr/bin/env bash
set -euo pipefail

MONGO_HOST=${MONGO_HOST:-test-mongodb}
MONGO_PORT=${MONGO_PORT:-27017}
DB_NAME=${DB_NAME:-ocr_test}
RETRIES=${RETRIES:-60}
SLEEP=${SLEEP:-1}

echo "Waiting for MongoDB to be available at ${MONGO_HOST}:${MONGO_PORT}..."
count=0
until mongosh --host "${MONGO_HOST}" --port ${MONGO_PORT} --eval "db.adminCommand('ping')" >/dev/null 2>&1; do
  if [ $count -ge $RETRIES ]; then
    echo "Timed out waiting for MongoDB"
    exit 1
  fi
  count=$((count+1))
  sleep ${SLEEP}
done

echo "Initializing single-node replica set 'rs0'..."
# Try to initiate, ignore errors if already initiated
mongosh --host "${MONGO_HOST}" --port ${MONGO_PORT} --eval "rs.initiate({_id: 'rs0', members: [{ _id: 0, host: \"${MONGO_HOST}:${MONGO_PORT}\" }]})" || true

# Wait for primary to be elected
count=0
until mongosh --quiet --host "${MONGO_HOST}" --port ${MONGO_PORT} --eval "rs.status().ok" 2>/dev/null | grep -q "1"; do
  if [ $count -ge $RETRIES ]; then
    echo "Timed out waiting for replica set primary"
    exit 1
  fi
  count=$((count+1))
  sleep ${SLEEP}
done

echo "Replica set initialized. Creating required unique indexes..."
# Create the unique index on quota_limits (user_id + usage_type + billing_cycle)
mongosh --host "${MONGO_HOST}" --port ${MONGO_PORT} <<EOJS
const db = db.getSiblingDB('${DB_NAME}');
try {
  db.quota_limits.createIndex({ user_id: 1, usage_type: 1, billing_cycle: 1 }, { unique: true });
  print('Created/verified unique index on quota_limits(user_id, usage_type, billing_cycle)');
} catch (e) {
  print('Index creation warning: ' + e);
}
EOJS

echo "Mongo init script completed."

