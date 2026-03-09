This folder should contain a file named `metrics_bearer_token` with the value of `METRICS_AUTH_TOKEN`.

Example (do NOT commit secrets):

    echo "$METRICS_AUTH_TOKEN" > monitoring/prometheus/secrets/metrics_bearer_token
    chmod 400 monitoring/prometheus/secrets/metrics_bearer_token

When running `docker-compose -f docker-compose.monitoring.yml up`, Prometheus will use
that file to send the Authorization header when scraping the application's `/metrics` endpoint.
