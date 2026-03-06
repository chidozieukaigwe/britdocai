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

````ini
[Unit]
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
````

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

GitHub Actions integration

- A ready-to-run workflow has been added at `.github/workflows/mongo-backup.yml`. It is `workflow_dispatch`-triggerable and also scheduled daily at 02:00 UTC.

- Required repository secrets (add these under Settings → Secrets and variables → Actions):
  - `MONGODB_URI` — the connection string used by `mongodump`.
  - `BACKUP_BUCKET` — S3 or MinIO target (e.g. `s3://my-backups-bucket/backups`).
  - `RETENTION_KEEP` — optional integer (number of snapshots to keep).
  - `MC_ALIAS` — optional, if using `mc` (MinIO) and the script relies on an alias.
  - `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` — if using the AWS CLI to upload to S3.

- Runner recommendation:
  - Use a **self-hosted runner** if your MongoDB is on a private network or dumps are large. Self-hosted runners can be colocated with network access to the DB and storage and avoid egress limits.
  - You may use `ubuntu-latest` (GitHub-hosted) only if it has network access to your MongoDB URI and to the backup storage endpoint.

- Quick steps to add a secret in GitHub:

```text
1. Open your repository on github.com
2. Go to Settings → Secrets and variables → Actions
3. Click "New repository secret"
4. Enter the name (for example `MONGODB_URI`) and the secret value
5. Click "Add secret"
```

- Notes on credentials and access:
  - Grant the minimal permissions required for the backup account (write access to the backup bucket only).
  - Prefer short-lived credentials or rotate keys regularly.
  - Store runner logs and alerts centrally (Slack/email) so failures are noticed.
