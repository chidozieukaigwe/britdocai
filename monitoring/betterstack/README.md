# BetterStack collector sample

This folder contains legacy helpers for pushing Prometheus-format metrics to BetterStack.
Metrics emission has been migrated to Sentry; these helpers are deprecated and kept for
reference only. Prefer `src/ocr_engine/metrics/sentry_metrics.py` and Sentry dashboards.

## Usage

- Install Vector (https://vector.dev/docs/setup/installation/).
- Set the `BETTERSTACK_API_KEY` environment variable on the host or in the runner.
- Start Vector pointing at this config:

```bash
export BETTERSTACK_API_KEY="<your-key>"
vector -c monitoring/betterstack/vector.toml
```

## Notes

Note: the Vector + BetterStack push flow is deprecated in this repository; metrics are now emitted to Sentry. If you must use BetterStack, these instructions remain as historical reference.

## Running Vector with Docker Compose (staging)

You can run a lightweight Vector collector alongside the `test-api` service for staging tests using
the provided `monitoring/betterstack/docker-compose.vector.yml`. This avoids running a full Prometheus
stack while allowing local scraping and forwarding to BetterStack.

Start with:

```bash
export BETTERSTACK_API_KEY="<your-key>"
docker-compose -f monitoring/betterstack/docker-compose.vector.yml up -d
```

## Vector configuration summary

The (deprecated) `vector.toml` file was originally configured to scrape `http://localhost:8000/metrics` and forward to BetterStack. New instrumentation should use Sentry metrics instead.

## Local push helper

The repository includes legacy helpers such as `local_vector_push.py` which are deprecated. Do not add new code that depends on `/metrics` being exposed.

## Notes about reloads

- The `ocr-api` service is configured to limit uvicorn's `--reload-dir` to application code (`/app/app` and `/app/src`) so edits to `monitoring/` or other tooling won't trigger automatic reloads. This keeps local tooling development from causing unnecessary server restarts.
