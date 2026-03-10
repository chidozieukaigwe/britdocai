## VM Deployment (Docker Compose)

This section shows a simple, production-friendly way to deploy the built Docker image to a single VM (DigitalOcean Droplet, EC2 instance, etc.) using `docker-compose`. The CI pipeline will build and push an image tagged by commit SHA (for example `ghcr.io/<org>/britdocai:<sha>`). The VM will pull that image and run containers from it.

Key ideas

- CI pushes an image to a registry.
- The VM pulls the image and restarts the service (via `docker-compose` or `docker run`).
- Use environment variable substitution so the `docker-compose` file references the image provided by the CI job (`IMAGE` environment variable).

Example `docker-compose.prod.yml`

```yaml
version: '3.8'
services:
	britdocai:
		image: "${IMAGE}"
		restart: unless-stopped
		environment:
			- ENV=production
			- MONGODB_URI=${MONGODB_URI}
			- REDIS_URL=${REDIS_URL}
			- STRIPE_SECRET_KEY=${STRIPE_SECRET_KEY}
		ports:
			- "80:80"
		logging:
			driver: json-file
			options:
				max-size: "10m"
				max-file: "3"
```

Notes:

- The `image` field uses `${IMAGE}` which will be supplied by the CI deploy step (exported as an environment variable on the remote host before running `docker-compose`).
- Keep secrets out of this file. Use an `.env` file or export values from a secrets manager into the VM environment (see below).

Example `.env` (store on the VM, not in source control)

```env
MONGODB_URI=mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/ocr_prod
REDIS_URL=redis://:password@redis-host:6379/0
STRIPE_SECRET_KEY=sk_live_xxx
# IMAGE will be set by the deploy script from CI
# IMAGE=ghcr.io/org/britdocai:abcdef1234
```

Example remote deploy script (what CI runs over SSH)

````bash
# run on the remote VM (example commands executed by CI via SSH)
set -euo pipefail

# IMAGE variable comes from CI: e.g. ghcr.io/org/britdocai:<sha>
export IMAGE="ghcr.io/my-org/britdocai:${COMMIT_SHA}"

# ensure .env exists and docker-compose file is present
cd /srv/britdocai || exit 1

# update image and restart with zero-downtime if possible
docker-compose pull || true
docker-compose up -d

# quick health check (adjust path as appropriate)
sleep 5
curl -fsS --max-time 10 http://localhost/health || {
	echo "Health check failed" 1>&2
	exit 1
}

echo "Deploy finished: ${IMAGE}"

**True end-to-end tests (true_e2e)**

- Purpose: `true_e2e` is a small, strict end-to-end test suite that exercises the application against real services (not mocks). It is intended as a release-quality smoke check rather than a fast PR gate.
- Why it is kept out of the default CI: these tests require external services, longer run time, and network access that can be flaky or slow. Running them on every push would block fast developer feedback and consume CI minutes.
- Scope in this repo: currently the `true_e2e` suite contains only 3 tests — small enough to act as a high-value smoke check that verifies the critical production paths.

Recommendations for running `true_e2e`

- Keep `true_e2e` out of the default `build_and_test` job. Run unit/integration/e2e in CI as fast gates; run `true_e2e` separately as described below.
- Run `true_e2e` on-demand (manual `workflow_dispatch`) and on a schedule (nightly or every 6–12 hours). Also run it manually as part of your release checklist before promoting an image to production.

Runner and networking guidance (why a self-hosted runner is recommended)

- Network access: `true_e2e` tests run against real services that may be inside your VPC, behind IP whitelists, or require private network routes. A GitHub-hosted runner runs in GitHub's cloud and will not, by default, have direct access to your private VPC or whitelisted services.
- Self-hosted runner benefit: a self-hosted runner (a VM you control inside the same cloud project or VPC) can reach internal services directly, obey your network policies, and run the tests against the exact topology used in production or staging.
- Alternative: if you cannot provide a self-hosted runner, you can run `true_e2e` on a cloud VM launched temporarily (via the workflow), or expose a test environment to the public internet behind temporary credentials — both approaches increase complexity and risk. A permanently provisioned self-hosted runner inside your secure network is simplest and most reliable.
- Secrets & safety: attach the `true_e2e` workflow to a protected GitHub `environment` and scope secrets there. Only the protected environment's approvals/roles should allow the runner to receive production-like credentials.

How the `true_e2e` workflow would be triggered

- `workflow_dispatch`: manual trigger from the GitHub Actions UI for on-demand runs (pre-release, after infra changes).
- `schedule`: run nightly or at a chosen cadence to catch regressions early (e.g., `cron: '0 2 * * *'` UTC).
- `repository_dispatch` or an explicit release script: allow an automated release process to request a `true_e2e` run as part of promotion.

Artifacts & reporting

- Upload junit XML, logs, and any failing traces as workflow artifacts so failures are easy to diagnose.
- Post summaries to Slack or open issues for failing runs to ensure visibility.

Example workflow (skeleton)

```yaml
name: True E2E (scheduled/manual)

on:
	workflow_dispatch:
	schedule:
		- cron: '0 2 * * *' # nightly UTC 02:00

jobs:
	true-e2e:
		runs-on: self-hosted  # runner inside your network/VPC
		environment: true-e2e  # protect secrets and require approval if desired
		timeout-minutes: 180
		steps:
			- uses: actions/checkout@v4
			- name: Run true_e2e suite
				run: |
					make test-true-e2e
			- name: Upload artifacts
				uses: actions/upload-artifact@v4
				with:
					name: true-e2e-results
					path: tests/results/*.xml
````

Summary

- Keep `true_e2e` off the default CI path to preserve fast feedback for developers.
- Run the small `true_e2e` suite on a protected, network-capable runner on-demand and on a schedule to ensure release confidence.

````

How CI injects `IMAGE` during SSH deploy

- The CI job exports `IMAGE=ghcr.io/<org>/britdocai:<sha>` and the SSH action runs commands that use that var. The SSH action example in the workflow uses `export IMAGE=...` before invoking `docker-compose` so the compose substitution picks it up.

Developer pre-commit autofix (local)

- Rationale: this repository uses a developer-side `pre-push` git hook to run `pre-commit` locally, apply autofixes, and block pushes when checks remain failing. The repository no longer runs `pre-commit` as a blocking GitHub Action to avoid CI-side auto-commits and unexpected writebacks.
- What was added:
	- `.githooks/pre-push` — runs `pre-commit run --all-files`, stages and commits any auto-fixed changes with the message `chore: apply pre-commit fixes [skip ci]`, then re-runs checks and aborts the push if failures remain.
	- `scripts/install-git-hooks.sh` — configures Git to use `.githooks` via `git config core.hooksPath .githooks` and makes the hook executable.
	- `CONTRIBUTING.md` — documents how to install and use the hooks.

Installation (developer machine):

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pre-commit
./scripts/install-git-hooks.sh
```

Notes:
- The hook attempts to source `.venv/bin/activate` if present so local virtualenvs provide consistent tool versions.
- The auto-commit message includes `[skip ci]` to avoid retriggering CI workflows. If you prefer the hook to abort instead of auto-committing fixes, edit `.githooks/pre-push`.
- If your repository previously required a `pre-commit` CI status in branch-protection, remove that requirement in GitHub settings because the blocking CI workflow has been removed.

Security and operational recommendations

- Store secrets on the VM in a protected `.env` with filesystem permissions limited to the deploy user (e.g., `chmod 600 /srv/britdocai/.env`).
- Use a least-privilege DB user and scoped storage credentials.
- Use SSH key authentication for CI (store the private key in GitHub Secrets) and restrict SSH access by IP where possible.
- Keep the VM patched and monitor disk, CPU, and logs.
- Keep the previous image tags available in the registry so a rollback is as simple as changing `IMAGE` to the previous tag.

Rollback strategy

- Manual rollback: set `IMAGE` to a previous image tag and run the same `docker-compose pull && docker-compose up -d` steps.
- Automated rollback: in CI, run a post-deploy health check and, on failure, SSH to the host and reset `IMAGE` to the previous tag or run `docker-compose rollback` if you use an orchestrator that supports it.

Manual rollback using `.env.prev`

If the CI deploy recorded the previous image in `.env.prev` (see the deploy workflow), you can restore it quickly with these commands on the VM:

```bash
cd /srv/britdocai
# read the PREV_IMAGE value recorded by CI
PREV=$(grep '^PREV_IMAGE=' .env.prev | cut -d'=' -f2-)
if [ -z "${PREV:-}" ]; then echo "No previous image recorded" && exit 1; fi
# update .env to point at the previous image
sed -i -e "s|^IMAGE=.*|IMAGE=${PREV}|" .env || echo "IMAGE=${PREV}" >> .env
# pull and restart
docker-compose pull || true
docker-compose up -d

# quick health check
sleep 5
curl -fsS --max-time 10 http://localhost/health || {
	echo "Rollback health check failed" 1>&2
	exit 1
}

echo "Rolled back to ${PREV}"
````

If you prefer to run the previous image directly without using the compose file:

```bash
docker run -d --name britdocai --restart=unless-stopped -p 80:80 ghcr.io/your-org/britdocai:<previous-tag>
```

Advanced notes

- For graceful zero-downtime deploys consider using a reverse proxy on the VM (nginx) and a short connection draining window during `docker-compose` restarts.
- For multiple VMs behind a load balancer, perform rolling deploys one host at a time.

**Canary (single VM) note:**

- The CI `deploy-canary` job in this repo runs the canary image side-by-side on the same VM using port 8081 (temporary). Ensure your VM firewall and any reverse proxy allow requests to that port or run synthetic smoke tests that target the canary port locally on the host. The canary container is ephemeral — CI removes it after checks pass or fails and uses the existing `.env.prev` rollback flow if problems are detected.
  See the smoke-test implementation in `scripts/canary_smoke_test.sh` for the concrete checks the CI job runs against the canary.

Automatic rollback: triggers & thresholds

Below are concrete triggers and conservative threshold examples you can use to decide when to perform an automatic rollback. These are suggestions — tune them for your traffic and SLAs.

- Immediate health-check failure
  - Trigger: post-deploy `/health` probe returns non-200 responses.
  - Threshold: 3 consecutive failures within 30 seconds.
  - Action: automatic rollback to previous image.

- Smoke tests fail
  - Trigger: scripted smoke tests (basic end-to-end flows) run by CI after deploy fail.
  - Threshold: any deterministic smoke test failure.
  - Action: automatic rollback.

- Canary error-rate spike
  - Trigger: canary instance shows 5xx error rate > 200% of baseline for 5 minutes.
  - Threshold: 200% of baseline and absolute 5xx rate > X/min (define X per traffic).
  - Action: rollback the canary; do not automatically rollback full fleet until canary confirms problem.

- Latency SLO breach (canary)
  - Trigger: P95 or P99 latency > 2x baseline for 5 minutes on canary.
  - Action: rollback canary automatically.

- Queue/backlog growth correlated to deploy
  - Trigger: consumer queue length grows > 5x normal in 10 minutes and error rates increase.
  - Action: consider rollback if correlation to deploy is strong; otherwise scale consumers first.

- DB migration failure
  - Trigger: migration script exits non-zero or app throws schema errors immediately after deploy.
  - Action: block automatic rollback if migration made irreversible changes — instead alert and run recovery playbook (restore from backup or apply reverse migration if available). For migrations that are reversible, rollback app and reverse migration if automated.

- Resource exhaustion on canary
  - Trigger: OOM, CPU > 90%, or disk usage spike within 5 minutes of canary deploy.
  - Action: rollback canary automatically.

Guidelines for safe automation

- Start with a narrow automatic rollback policy: health-check failures and smoke-test failures only. These are low-risk, easy to detect, and reversible.
- Use canaries: deploy to a single host or a small percentage of traffic first. Only automatic-rollback on canary failures; require human approval for full-fleet rollbacks unless failure is obvious.
- Alert loudly: always send an alert (Slack/PagerDuty/email) when an automatic rollback occurs with the reason and the commit SHA.
- Record deploy metadata: keep commit SHA, image tag, and timestamps in your deployment logs to aid debugging and post-mortem.

How this repository handles rollback

- The CI deploy step writes the current `IMAGE` to `/srv/britdocai/.env` and records the previous image in `/srv/britdocai/.env.prev` before updating. If the health check fails, the deploy script attempts to read `.env.prev` and automatically restore the previous image (see workflow). The manual rollback commands in this document let operators restore `.env.prev` themselves if needed.

## Secrets Migration

- **Purpose:** Move repository-local environment variables into a GitHub `environment` (for example `production`) so CI deploy jobs can consume them securely. The migration copies values from the repository `.env` (or exported env vars) into environment-scoped secrets via the `gh` CLI.

- **Script:** `scripts/migrate_secrets_to_env.sh` — reads `./.env`, uses sensible name fallbacks, supports `--dry-run`, and can authenticate `gh` non-interactively using `GITHUB_TOKEN` from `.env`.

- **Where it fits in the deploy flow:**
  - Prepare and validate `.env` locally (do not commit this file).
  - Run the migration to copy values from `.env` into the GitHub `production` environment secrets.
  - The CI deploy workflow (`.github/workflows/ci-deploy.yml`) then uses those environment-scoped secrets when executing `deploy_secrets` and `deploy` jobs.

- **Prerequisites:**
  - Install GitHub CLI (`gh`) and have repo admin permissions.
  - Populate repository root `.env` with the secret values you want migrated (do not commit this file).
  - Option A: set `GITHUB_TOKEN` in `.env` so the script can authenticate non-interactively. Option B: run `gh auth login` interactively beforehand.

- **Safe workflow (recommended):**
  1.  Verify your `.env` contains the values you intend to migrate (it's OK if some are missing; the script will skip them).
  2.  Run a dry-run to confirm what will be created (no changes):

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=production ./scripts/migrate_secrets_to_env.sh --dry-run
```

    - The script will report which secret names it found (masked) and which are missing.
    3. When satisfied, run the real migration (non-interactive if `GITHUB_TOKEN` is present in `.env`, otherwise ensure `gh auth login` is done first):

```bash
GH_OWNER=your-github-owner GH_REPO=britdocai ENV=production ./scripts/migrate_secrets_to_env.sh
```

    - The script will set each found secret into the specified GitHub `environment` for the given repo.

- **Verification & follow-up:**
  - Verify results at the GitHub UI: Repository → Settings → Environments → `production` → Secrets.
  - Rotate any long-lived test secrets after migration.
  - Protect the `production` environment with approvals/reviewers if human gating is required before deploys can receive secrets.

- **Notes & safety:**
  - The script skips secrets that are not present in `.env`. Populate `.env` and use `--dry-run` until you are satisfied.
  - Do not commit real secrets into the repo. Keep `.env` local and out of public backups.
  - The CI workflow (`.github/workflows/ci-deploy.yml`) is the source of truth for secret names the deploy expects; ensure your `.env` maps to those names. The migration script implements sensible fallbacks (for example `MONGODB_PASSWORD` → `DB_PASSWORD`).
