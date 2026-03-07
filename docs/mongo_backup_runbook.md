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

Retention dry-run example

If you want to preview which files would be deleted by the retention policy without removing them, use the `--dry-run` (or `-n`) flag. Example:

```bash
export BACKUP_BUCKET="s3://my-backups-bucket/backups"
# show which files would be deleted, keeping the 7 most recent
bash scripts/mongo_retention.sh --dry-run --keep=7
```

When you're confident with the selection, run the same command without `--dry-run` to perform deletion:

```bash
bash scripts/mongo_retention.sh --keep 7
```

Self-hosted runner and VM (Droplet) setup

This section shows how to provision a small VM (for example a DigitalOcean Droplet) and register it as a GitHub Actions self-hosted runner. A self-hosted runner is useful because it gives stable network access to MongoDB and backup storage and keeps backups isolated from application hosts.

1. Prepare the host (Ubuntu example)

```bash
# create a non-root user and install prerequisites
sudo adduser --disabled-password --gecos "" actions
sudo usermod -aG sudo actions
sudo apt update
sudo apt install -y curl ca-certificates jq tar gzip mongodb-database-tools awscli
# optional: install mc for MinIO
# curl -fsSL https://dl.min.io/client/mc/release/linux-amd64/mc -o /usr/local/bin/mc && sudo chmod +x /usr/local/bin/mc
sudo -u actions mkdir -p /home/actions/actions-runner
sudo chown -R actions:actions /home/actions
```

2. Get a registration token

- UI: GitHub → Repository → Settings → Actions → Runners → Add runner → follow UI and copy token.
- API (scriptable) — using a PAT with `repo` scope:

```bash
export GH_PAT="ghp_xxx"
curl -X POST -H "Authorization: token ${GH_PAT}" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/OWNER/REPO/actions/runners/registration-token \
  | jq -r .token
```

3. Download & configure the runner (replace OWNER/REPO and TOKEN)

```bash
sudo -u actions bash -lc '
cd /home/actions/actions-runner
curl -o actions-runner.tar.gz -L https://github.com/actions/runner/releases/download/v2.308.0/actions-runner-linux-x64-2.308.0.tar.gz
tar xzf actions-runner.tar.gz
./config.sh --url https://github.com/OWNER/REPO --token YOUR_REG_TOKEN \
  --name backup-runner-01 --labels backup,self-hosted --work _work --unattended
'
```

4. Install and run as a service (recommended)

```bash
sudo -u actions bash -lc 'cd /home/actions/actions-runner && sudo ./svc.sh install'
sudo -u actions bash -lc 'cd /home/actions/actions-runner && sudo ./svc.sh start'
sudo systemctl status actions.runner.* --no-pager
```

5. Alternative systemd unit (manual)

Create `/etc/systemd/system/actions-runner-backup.service` with:

```
[Unit]
Description=GitHub Actions Runner (backup)
After=network.target

[Service]
User=actions
WorkingDirectory=/home/actions/actions-runner
Environment=RUNNER_TOOL_CACHE=/home/actions/.cache
ExecStart=/home/actions/actions-runner/run.sh
Restart=always
StartLimitIntervalSec=0

[Install]
WantedBy=multi-user.target
```

Then enable & start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now actions-runner-backup.service
```

6. Use runner labels in workflows

In your workflow YAML, target this runner with the labels you set (`self-hosted` and `backup`):

```yaml
jobs:
  backup:
    runs-on: [self-hosted, backup]
    steps:
      - name: Run backup script
        run: bash scripts/mongo_backup.sh
        env:
          MONGODB_URI: ${{ secrets.MONGODB_URI }}
          BACKUP_BUCKET: ${{ secrets.BACKUP_BUCKET }}
```

7. Quick install script (non-interactive)

Place and run this on the host (edit OWNER/REPO and pass the registration token as the first argument):

```bash
#!/bin/bash
set -euo pipefail
OWNER=OWNER
REPO=REPO
TOKEN="$1"
RUNNER_DIR=/home/actions/actions-runner
RUNNER_NAME=backup-runner-01
LABELS="backup,self-hosted"
ARCHIVE_URL="https://github.com/actions/runner/releases/download/v2.308.0/actions-runner-linux-x64-2.308.0.tar.gz"

useradd -m -s /bin/bash actions || true
mkdir -p $RUNNER_DIR
chown actions:actions $RUNNER_DIR

sudo -u actions bash -lc "
cd $RUNNER_DIR
curl -o actions-runner.tar.gz -L $ARCHIVE_URL
tar xzf actions-runner.tar.gz
./config.sh --url https://github.com/$OWNER/$REPO --token $TOKEN --name $RUNNER_NAME --labels $LABELS --work _work --unattended
sudo ./svc.sh install
sudo ./svc.sh start
"
```

8. DigitalOcean Droplet quick flow (high-level)

- Create Droplet: Ubuntu 22.04, size 2 vCPU / 4 GB RAM, add your SSH key, choose region near your DB/storage.
- SSH in and run the prep steps above, then register the runner using the token from GitHub.

9. Security & operational checklist

- Use SSH keys and restrict SSH to admin IPs.
- Use a least-privilege DB user (read-only) and a storage user scoped to the backup prefix.
- Place the runner in the same VPC or network as the DB/storage when possible.
- Monitor runner and backup job logs and alert on failures.

This completes the self-hosted runner and Droplet guidance. Use the `workflow_dispatch` trigger to run a manual test after the runner shows `Idle` in the GitHub UI.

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

Steps:
Overview (one line)

You’ll set up a small VM (recommended Ubuntu), install the runner app, register it with your repo using a short-lived token, then run it as a systemd service so GitHub Actions can dispatch jobs to it.
Prepare the host (example: Ubuntu 22.04)
Create a dedicated user and directories, install prerequisites:

# run as a user with sudo

sudo adduser --disabled-password --gecos "" actions
sudo usermod -aG sudo actions
sudo apt update
sudo apt install -y curl ca-certificates jq tar gzip
sudo -u actions mkdir -p /home/actions/actions-runner
sudo chown -R actions:actions /home/actions

Get a registration token (two options)
UI (simplest): GitHub → Repository → Settings → Actions → Runners → Add runner → select OS → copy the URL and token shown.
API (scriptable) — using a Personal Access Token (PAT) with repo scope:

# export GH_PAT with a PAT that can create runner tokens (store it temporarily)

export GH_PAT="ghp_xxx"

# for repository runner:

curl -X POST -H "Authorization: token ${GH_PAT}" \
 -H "Accept: application/vnd.github+json" \
 https://api.github.com/repos/OWNER/REPO/actions/runners/registration-token \
 | jq -r .token

Note: the returned token is short-lived (~1 minute). Use it immediately.
Download & configure the runner (replace OWNER/REPO and TOKEN)

# run as the actions user

sudo -u actions bash -lc '
cd /home/actions/actions-runner

# download the runner (GitHub shows exact URL per OS; example below for Linux x64)

curl -o actions-runner.tar.gz -L https://github.com/actions/runner/releases/download/v2.308.0/actions-runner-linux-x64-2.308.0.tar.gz
tar xzf actions-runner.tar.gz

# configure (unattended), set labels: backup and self-hosted

./config.sh --url https://github.com/OWNER/REPO --token YOUR_REG_TOKEN \
 --name backup-runner-01 --labels backup,self-hosted --work \_work --unattended
'

Replace YOUR_REG_TOKEN with the token from step 2.
--name is the machine name shown in GitHub; pick something descriptive.
Install and run as a service (recommended)
The runner distribution includes helper scripts; as the actions user:

# install the runner as a service (creates a systemd unit)

sudo -u actions bash -lc 'cd /home/actions/actions-runner && sudo ./svc.sh install'
sudo -u actions bash -lc 'cd /home/actions/actions-runner && sudo ./svc.sh start'

Verify:
sudo systemctl status actions.runner.\* --no-pager

Manual systemd unit (if you prefer to manage it manually)
Example unit file (create as root /etc/systemd/system/actions-runner-backup.service):

[Unit]
Description=GitHub Actions Runner (backup)
After=network.target

[Service]
User=actions
WorkingDirectory=/home/actions/actions-runner
Environment=RUNNER_TOOL_CACHE=/home/actions/.cache
ExecStart=/home/actions/actions-runner/run.sh
Restart=always
StartLimitIntervalSec=0

[Install]
WantedBy=multi-user.target

Then enable & start:
sudo systemctl daemon-reload
sudo systemctl enable --now actions-runner-backup.service

Use it in workflows (exact example)
In your workflow YAML use the label you set:
jobs:
backup:
runs-on: [self-hosted, backup]
steps: - name: Run backup script
run: bash scripts/mongo_backup.sh
env:
MONGODB_URI: ${{ secrets.MONGODB_URI }}
BACKUP_BUCKET: ${{ secrets.BACKUP_BUCKET }}

runs-on: [self-hosted, backup] ensures the job goes to runners with both self-hosted and backup labels.
Updating/Upgrading or Removing the runner
To upgrade: stop service, replace runner files with new release tarball, re-run ./config.sh only if needed.
To remove (de-register): on the runner machine:
cd /home/actions/actions-runner

# optionally get a removal token from GitHub (or use config.sh remove)

sudo ./svc.sh stop
./config.sh remove --unattended --token YOUR_REMOVE_TOKEN

You can also remove the runner from the GitHub UI (Settings → Actions → Runners).
Security & operational notes (short)
Registration token is short‑lived — don't store it. Use the UI or ephemeral PAT to fetch it and run config.sh immediately.
Limit SSH access to the runner (allow only admin IPs).
Use a least-privilege DB user (read-only), and a bucket policy scoped to the backup prefix.
Monitor the runner via systemctl and GitHub runner UI; send alerts on failures.
If DB or storage are on a private network, run the runner inside that same VPC or subnet (self-hosted runner works well here).
Example quick install script (non-interactive)
Place this on the host and run as root (edit OWNER/REPO and provide token via env):

#!/bin/bash
set -euo pipefail
OWNER=OWNER
REPO=REPO
TOKEN="$1" # pass the registration token as first arg
RUNNER_DIR=/home/actions/actions-runner
RUNNER_NAME=backup-runner-01
LABELS="backup,self-hosted"
ARCHIVE_URL="https://github.com/actions/runner/releases/download/v2.308.0/actions-runner-linux-x64-2.308.0.tar.gz"

useradd -m -s /bin/bash actions || true
mkdir -p $RUNNER_DIR
chown actions:actions $RUNNER_DIR

sudo -u actions bash -lc "
cd $RUNNER_DIR
curl -o actions-runner.tar.gz -L $ARCHIVE_URL
tar xzf actions-runner.tar.gz
./config.sh --url https://github.com/$OWNER/$REPO --token $TOKEN --name $RUNNER_NAME --labels $LABELS --work \_work --unattended
sudo ./svc.sh install
sudo ./svc.sh start
"

Call with sudo ./install-runner.sh REG_TOKEN.
Final checks you should run after registration

Confirm the runner appears on GitHub under repository Actions → Runners and shows status Idle.
Trigger a small test workflow with workflow_dispatch to ensure jobs reach the runner.
Confirm network access from the runner to MONGODB_URI and to your storage endpoint:

# from the runner

mongo --username user --password pass --quiet --eval 'db.runCommand({ ping: 1 })' "$MONGODB_URI"
aws s3 ls "$BACKUP_BUCKET" # or `mc ls` for MinIO

a DigitalOcean Droplet is exactly one way to provision the small VM I meant. "VM" just means a virtual machine (a small server) you control; a Droplet is DigitalOcean's VM product. Other providers offer the same (AWS EC2, GCP Compute Engine, Azure VM, Linode, Hetzner, etc.).

What I recommend and why (brief)

Use a small VM running an LTS Ubuntu (e.g., Ubuntu 22.04) because it's simple, well-documented, and lightweight to run the backup/runner service.
A Droplet/VM gives you a stable host that:
Runs scheduled backups reliably (cron/systemd) or acts as a self-hosted GitHub Actions runner.
Has stable network access to your MongoDB and to S3/MinIO.
Is isolated from application containers so backups won’t affect live traffic.
Provider choices (examples)

DigitalOcean Droplet — cheap, easy, fast to set up (good for small teams).
AWS EC2 / GCP Compute / Azure VM — good if your DB/storage already live in the same cloud (keeps traffic internal).
Linode / Hetzner — lower-cost alternatives.
On‑prem VM or existing admin server — fine if you already have one and can secure it.
Recommended VM sizing (starter)

Minimum: 1 vCPU, 2 GB RAM, 20–30 GB SSD (for small DBs and the runner).
Recommended for reliability: 2 vCPU, 4 GB RAM, 50 GB SSD.
Use a region/VPC close to your MongoDB and backup storage to avoid egress/network latency.
Networking & access notes

If MongoDB/storage are in a private VPC, place the VM in the same VPC/subnet or use VPN/peering so traffic stays private.
Open only necessary ports (SSH from admin IPs). Use SSH keys — do NOT use password SSH for the runner.
Give the VM outbound access to the storage endpoint (S3/MinIO).
Security checklist (minimum)

Create a non-root user (e.g., actions) for the runner/backup process.
Install only required tools (mongodump, aws or mc).
Use least‑privilege DB and storage credentials.
Rotate keys and monitor backup logs.
Quick DigitalOcean Droplet flow (high level)

Create Droplet using the DO web console or API:
Image: Ubuntu 22.04 LTS
Size: 2 vCPU / 4GB (recommended)
Add your SSH public key
Choose region (near DB/storage)
SSH in:

ssh root@DROPLET_IP
Create user and install tools:

sudo adduser --disabled-password --gecos "" actions
sudo usermod -aG sudo actions
sudo apt update
sudo apt install -y mongodb-database-tools awscli ca-certificates curl

# optionally install mc for MinIO:

# curl -fsSL https://dl.min.io/client/mc/release/linux-amd64/mc -o /usr/local/bin/mc && sudo chmod +x /usr/local/bin/mc

Pull the repo / install runner / configure cron or systemd as shown previously.
Cost & maintenance

DigitalOcean: small droplets start ~$4–$12/mo; larger sizes more.
Keep the VM patched, monitor disk, and snapshot it periodically.
