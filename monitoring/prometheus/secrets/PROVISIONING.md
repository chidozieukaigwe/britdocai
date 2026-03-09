Rotation & provisioning
=======================

This document describes how to rotate the `METRICS_AUTH_TOKEN` used by Prometheus to scrape
the application's `/metrics` endpoint, and how to provision it via Docker secrets or other
secret managers.

1) Local rotation (developer machine)

- Run the helper script to create a new token and write it to `monitoring/prometheus/secrets/metrics_bearer_token`:

```bash
./scripts/rotate_metrics_token.sh
```

- The script writes the token to the file and sets secure permissions (`600`). Do NOT commit the file.

2) Docker Swarm

- If you run Prometheus as a Docker Swarm stack, use the script with `--swarm` to (re)create the
  `metrics_bearer_token` secret in the swarm:

```bash
./scripts/rotate_metrics_token.sh --swarm
```

- The `docker-compose.monitoring.yml` file defines a `secrets:` entry that references the local
  `monitoring/prometheus/secrets/metrics_bearer_token` file for convenience; in production you should
  provide the secret via your orchestration/CI system and avoid storing plaintext files on disk.

3) Kubernetes

- Create or update a Kubernetes `Secret` with the token and mount it into the Prometheus Pod. Ensure
  your Prometheus scrape config uses `/run/secrets/metrics_bearer_token` (the path recommended by this repo).

4) CI / Production

- Store the secret in a managed secrets store (GitHub Actions Secrets, Vault, AWS Secrets Manager, GCP Secret Manager, etc.).
- Update your deployment automation to provide the secret to the Prometheus host/container at deploy time.

5) Rotate safely

- After rotating the token, restart or reload Prometheus so it picks up the new bearer token file or secret.
- Rotate corresponding secrets in CI, staging and production at the same time to avoid missed scrapes.

6) GitHub Environment Secrets (recommended for CI/production)

- Store `METRICS_AUTH_TOKEN` in a GitHub Environment for the target environment (staging, production).
- To rotate the token, generate a new token locally and update the environment secret via the GitHub UI or `gh` CLI. Example using `gh`:

  ```bash
  # generate a token locally (script) and save to variable
  TOKEN=$(./scripts/rotate_metrics_token.sh --print 2>/dev/null || openssl rand -base64 32)
  # set the environment secret (replace <env> with your environment name)
  gh secret set METRICS_AUTH_TOKEN -b"$TOKEN" --env <env>
  ```

  Note: `gh` may require installation and authentication. Alternatively, update the secret via GitHub web UI or your secrets automation tooling.

- In your deployment/runner, ensure the environment secret is made available to the host or container that runs Prometheus. For example, in a deployment job you can write the secret to the expected path before starting Prometheus:

  ```bash
  mkdir -p monitoring/prometheus/secrets
  printf "%s" "$METRICS_AUTH_TOKEN" > monitoring/prometheus/secrets/metrics_bearer_token
  chmod 600 monitoring/prometheus/secrets/metrics_bearer_token
  docker-compose -f docker-compose.monitoring.yml up -d
  ```

Security note: If the token has been committed, rotate it immediately and remove it from history (use BFG or git filter-repo). Never expose tokens in CI logs; prefer `gh secret set` or the web UI which keep values hidden.
