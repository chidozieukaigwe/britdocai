# MongoDB M0 Backup Runbook (MVP)

Purpose

- Provide a repeatable backup and restore procedure for Atlas M0 (or any Mongo URI) using logical dumps (`mongodump`) and S3-compatible storage.

Prerequisites

- Install MongoDB Database Tools (`mongodump`, `mongorestore`).
- Install AWS CLI (`aws`) or another S3-compatible client and configure credentials.
- Ensure `MONGODB_URI` and `BACKUP_BUCKET` are available to the host that will run backups.

Scripts added

- `scripts/mongo_backup.sh` — creates a gzipped archive of the DB and uploads to `BACKUP_BUCKET`.
- `scripts/mongo_retention.sh` — keeps the most recent N backups and deletes older files.

Quick usage

```bash
# Example environment (export or set in systemd/cron file)
export MONGODB_URI="mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/ocr_prod?retryWrites=true&w=majority"
export BACKUP_BUCKET="s3://my-backups-bucket/backups"
export RETENTION_KEEP=14

# Run backup now
/path/to/repo/scripts/mongo_backup.sh
```

Cron example (daily at 02:00 UTC)

- Add to crontab via `crontab -e` on the backup host:

```cron
0 2 * * * /usr/bin/env bash /path/to/repo/scripts/mongo_backup.sh >> /var/log/mongo_backup.log 2>&1
```

systemd service + timer example

- Create `/etc/systemd/system/mongo-backup.service`:

```ini
[Unit]
Description=MongoDB backup job

[Service]
Type=oneshot
Environment=MONGODB_URI=%t
Environment=BACKUP_BUCKET=s3://my-backups-bucket/backups
ExecStart=/usr/bin/env bash /srv/britdocai/scripts/mongo_backup.sh
```

- Create `/etc/systemd/system/mongo-backup.timer` to run daily at 02:00:

```ini
[Unit]
Description=Run MongoDB backup daily

[Timer]
OnCalendar=*-*-* 02:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

Restore test (run in staging)

```bash
# Download
aws s3 cp "${BACKUP_BUCKET}/ocr_backup_20260306T020000Z.gz" /tmp/ocr_restore.gz

# Restore to staging (do not run against production unless intended)
export RESTORE_URI="mongodb://staging-user:pass@staging-host:27017/ocr_test"
mongorestore --uri="${RESTORE_URI}" --archive=/tmp/ocr_restore.gz --gzip --drop
```

Notes & caveats

- Atlas M0 does not provide continuous PITR; logical backups may miss recent oplog entries between dumps.
- For larger datasets or production use, upgrade to M10+ for managed snapshots and PITR.
- Test restores routinely and verify application integrity after restores.
