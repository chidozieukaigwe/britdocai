#!/bin/bash
set -euo pipefail

# install-runner.sh
# Usage: sudo ./install-runner.sh <GITHUB_REGISTRATION_TOKEN> OWNER REPO
# Example: sudo ./install-runner.sh ghf_xxx my-org my-repo

if [ "$#" -lt 3 ]; then
  echo "Usage: $0 <REG_TOKEN> <OWNER> <REPO>" 1>&2
  exit 2
fi

TOKEN="$1"
OWNER="$2"
REPO="$3"
RUNNER_DIR=/home/actions/actions-runner
RUNNER_NAME="backup-runner-01"
LABELS="backup,self-hosted"
ARCHIVE_URL="https://github.com/actions/runner/releases/download/v2.308.0/actions-runner-linux-x64-2.308.0.tar.gz"

# create user
id -u actions >/dev/null 2>&1 || useradd -m -s /bin/bash actions || true
mkdir -p "$RUNNER_DIR"
chown actions:actions "$RUNNER_DIR"

# download and install runner as actions user
sudo -u actions bash -lc "
cd $RUNNER_DIR
curl -o actions-runner.tar.gz -L $ARCHIVE_URL
tar xzf actions-runner.tar.gz
./config.sh --url https://github.com/$OWNER/$REPO --token $TOKEN --name $RUNNER_NAME --labels $LABELS --work _work --unattended
sudo ./svc.sh install
sudo ./svc.sh start
"

echo "Runner installed and started. Check systemctl status or the GitHub Actions runners UI."
