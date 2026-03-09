This folder should contain a file named `metrics_bearer_token` with the value of `METRICS_AUTH_TOKEN`.

Local/host usage (do NOT commit secrets):

        echo "$METRICS_AUTH_TOKEN" > monitoring/prometheus/secrets/metrics_bearer_token
        chmod 400 monitoring/prometheus/secrets/metrics_bearer_token

When running `docker-compose -f docker-compose.monitoring.yml up`, Prometheus will use
that file to send the Authorization header when scraping the application's `/metrics` endpoint.

## CI / GitHub Actions usage

The provided GitHub workflow (`.github/workflows/ci_smoke.yml`) runs the `scripts/ci_smoke_check.sh`
script against a deployed environment and does not rely on the local `/monitoring/prometheus/secrets`
directory. Instead, pass `api_url` and `metrics_token` as workflow inputs and they will be injected as
environment variables into the job at runtime.

How it works:

- The workflow is manually dispatched from Actions → CI Smoke — provide `api_url` (e.g. https://staging.example.com)
  and `metrics_token` (the value of `METRICS_AUTH_TOKEN`).
- The workflow sets `API_URL` and `METRICS_AUTH_TOKEN` for the `ci_smoke_check.sh` script.
- The script calls `${API_URL}/health/ready` and scrapes `${API_URL}/metrics` with `Authorization: Bearer ${METRICS_AUTH_TOKEN}`.

Example manual dispatch inputs:

    api_url: https://staging.example.com
    metrics_token: <redacted-secret-value>

Security notes:

- Never commit secrets into the repo. For automated runs, store `metrics_token` in GitHub Actions as a secret
  and reference it in a reusable pipeline or environment variable. This manual workflow intentionally accepts the token
  as an input so you can quickly validate a deployment; for scheduled/automated runs, use encrypted secrets.
- The local `metrics_bearer_token` file is only useful for running Prometheus locally or in your staging Docker host.
