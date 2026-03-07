# GitHub Environments & Scoped Secrets

This document explains GitHub Environments, how they protect sensitive deploy jobs, and how to move repository secrets into an Environment so only targeted workflows receive them.

Why use an Environment

- Environments are a GitHub construct you attach to workflow jobs using `environment: <name>`. They let you:
  - Scope secrets so they are only provided to jobs that target that environment.
  - Require manual approvals (required reviewers) before a job runs in that environment.
  - Restrict which branches can deploy to the environment.
  - Provide an auditable approval trail for production-affecting runs.

High level workflow

1. Create an Environment in your repository (Settings → Environments → New environment).
2. Add environment-scoped secrets (these are distinct from repo secrets) via the UI or API.
3. Configure protection rules (required reviewers, branch restrictions) as needed.
4. Update your deployment workflow job(s) to include `environment: <name>`. When the job runs, GitHub will only inject environment secrets after the environment's protections are satisfied.

UI steps (recommended)

1. Go to the repo on GitHub → Settings → Environments.
2. Click `New environment`, name it (e.g., `production`, `true-e2e`).
3. Under the environment, add `Secrets` and `Variables` — these are not visible to the repo except via the UI.
4. Under `Protection rules`, optionally add `Required reviewers` or restrict which branches may trigger deployments.

Using the `gh` CLI (example)

- Create an environment (via REST API):

```bash
# create environment via GH API (example)
gh api repos/:owner/:repo/environments -f name=true-e2e
```

- Add a secret to the environment (requires encrypted value using the repo's public key for the environment). The UI is simpler; for automation see GitHub REST docs: https://docs.github.com/rest/actions/secrets#

Moving secrets from repository to environment

- Identify secrets currently used by deploy jobs (e.g. `MONGODB_URI`, `STRIPE_SECRET_KEY`, `DEPLOY_SSH_KEY`).
- In the repo Settings → Secrets → Actions, remove or rotate the repo-scoped secrets after you successfully add them to the environment to avoid duplication.
- Add the same secret names under the environment. Jobs that target the environment will receive those environment secrets instead of repo secrets.

Workflow example

```yaml
jobs:
  deploy:
    runs-on: ubuntu-latest
    environment: production # environment name configured in the repo settings
    steps:
      - uses: actions/checkout@v4
      - name: Deploy
        run: ./deploy.sh
```

Notes and safety

- Environment secrets are only injected when a job targets that environment and arrives at that step after any required approvals. They are not available to other jobs in the workflow that do not specify the environment.
- Use `environment` for `deploy_secrets`, `deploy`, and `true-e2e` jobs — anything that needs production-like credentials.
- Keep least privilege: only give the environment the secrets the job actually needs.

Auditability & approvals

- When `Required reviewers` are added, an approver will be prompted in the GitHub UI to allow the environment job to proceed. The approval is recorded with a timestamp and approver identity.

Rollout checklist for moving secrets

1. Add environment `true-e2e` and/or `production` in repo Settings → Environments.
2. Add required secrets to environment via UI.
3. Update workflows to include `environment: <name>` for jobs that need them.
4. Trigger a manual `workflow_dispatch` run; ensure approvals are completed and the job runs and receives secrets.
5. Once verified, remove or rotate the repo-scoped secrets if you no longer want them available to all workflows.

Automating secret migration with `gh` CLI

You can use the `gh` CLI to programmatically add secrets to an Environment. This repo includes `scripts/migrate_secrets_to_env.sh` which:

- Reads secret values from environment variables (preferred) or interactively prompts for values.
- Uses `gh secret set <NAME> --env <environment> --repo <owner>/<repo>` to store each secret in the environment.

Example usage (local machine with `gh` authenticated):

```bash
export GH_OWNER=my-org
export GH_REPO=britdocai
export ENV=production
# set values in env, or you will be prompted
export MONGODB_URI='mongodb+srv://user:pass@...'
export DEPLOY_SSH_KEY="$(cat ~/.ssh/id_rsa)"
./scripts/migrate_secrets_to_env.sh
```

After running, verify secrets in the repo Settings → Environments → <environment> → Secrets.

References

- GitHub Docs — Environments: https://docs.github.com/en/actions/deployment/targeting-different-environments/using-environments-for-deployment
- GitHub Docs — Encrypted secrets for environments: https://docs.github.com/en/actions/security-guides/encrypted-secrets
