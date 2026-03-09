BetterStack collector sample
===========================

This folder contains a sample Vector configuration that scrapes Prometheus-format metrics
from a locally running app and forwards them to BetterStack.

Usage
-----

- Install Vector (https://vector.dev/docs/setup/installation/).
- Set the `BETTERSTACK_API_KEY` environment variable on the host or in the runner.
- Start Vector pointing at this config:

```bash
export BETTERSTACK_API_KEY="<your-key>"
vector -c monitoring/betterstack/vector.toml
```

Notes
-----
- The `uri` field uses `https://api.betterstack.com/metrics/ingest` as a placeholder — verify the exact ingestion endpoint in BetterStack docs and update if necessary.
- Prefer running the collector on the same host as the app (localhost scrape) to avoid exposing `/metrics` publicly.
- After ingestion is working, create a CI smoke-check that verifies metric presence via BetterStack's Metrics API.