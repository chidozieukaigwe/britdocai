#!/usr/bin/env python3
"""Local Vector-like push script for BetterStack.

Usage examples:

  # Provide full ingest URL via env
  BETTERSTACK_INGEST_URL="https://s1943418.eu-fsn-3.betterstackdata.com/metrics?source_token=SLdKtP5G..." \
    python3 monitoring/betterstack/local_vector_push.py

  # Or provide host + token
  BETTERSTACK_INGEST_HOST="s1943418.eu-fsn-3.betterstackdata.com" \
  BETTERSTACK_SOURCE_TOKEN="SLdKtP5G..." \
  python3 monitoring/betterstack/local_vector_push.py --metrics-url http://localhost:8000/metrics

The script fetches the configured `--metrics-url` and POSTs the raw text to BetterStack's
metrics ingest endpoint with the correct Content-Type header.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from typing import Optional

import requests

DEFAULT_METRICS_URL = os.environ.get(
    "TARGET_METRICS_URL", "http://localhost:8000/metrics"
)
# Prefer local/testing push env vars, fall back to global ones if not present.
DEFAULT_INGEST_URL = os.environ.get("BETTERSTACK_LOCAL_INGEST_URL") or os.environ.get(
    "BETTERSTACK_INGEST_URL"
)
DEFAULT_INGEST_HOST = os.environ.get("BETTERSTACK_LOCAL_INGEST_HOST") or os.environ.get(
    "BETTERSTACK_INGEST_HOST"
)
DEFAULT_SOURCE_TOKEN = os.environ.get(
    "BETTERSTACK_LOCAL_SOURCE_TOKEN"
) or os.environ.get("BETTERSTACK_SOURCE_TOKEN")


def build_ingest_url(
    ingest_url: Optional[str], host: Optional[str], token: Optional[str]
) -> Optional[str]:
    # If a full ingest URL is provided, prefer it but ensure it includes a
    # source token (or attach one) to avoid accidentally calling the
    # telemetry API which can create/manage sources.
    if ingest_url:
        # Refuse obvious telemetry API endpoints to avoid accidental source creation.
        lower = ingest_url.lower()
        if "/api/v1/sources" in lower or (
            "/sources" in lower and "/metrics" not in lower
        ):
            return None
        if "source_token=" in ingest_url:
            return ingest_url
        if token:
            sep = "&" if "?" in ingest_url else "?"
            return f"{ingest_url}{sep}source_token={token}"
        return None

    # Build from host + token when provided.
    if host and token:
        return f"https://{host}/metrics?source_token={token}"
    return None


def fetch_metrics(
    metrics_url: str, timeout: int = 10, auth_token: Optional[str] = None
) -> str:
    headers = {}
    if auth_token:
        # Prefer Authorization Bearer token, fall back to X-METRICS-AUTH
        headers["Authorization"] = f"Bearer {auth_token}"
    resp = requests.get(metrics_url, timeout=timeout, headers=headers)
    resp.raise_for_status()
    return resp.text


def push_metrics(ingest_url: str, payload: str, timeout: int = 10) -> requests.Response:
    headers = {"Content-Type": "text/plain; version=0.0.4"}
    return requests.post(
        ingest_url, headers=headers, data=payload.encode("utf-8"), timeout=timeout
    )


def push_metrics_with_auth_header(
    ingest_url: str, payload: str, token: str, timeout: int = 10
) -> requests.Response:
    headers = {
        "Content-Type": "text/plain; version=0.0.4",
        "Authorization": f"Bearer {token}",
    }
    return requests.post(
        ingest_url, headers=headers, data=payload.encode("utf-8"), timeout=timeout
    )


def main() -> int:
    p = argparse.ArgumentParser(
        description="Fetch local /metrics and push to BetterStack ingest endpoint"
    )
    p.add_argument(
        "--metrics-url",
        default=DEFAULT_METRICS_URL,
        help="URL to scrape metrics from (default: %(default)s)",
    )
    p.add_argument(
        "--ingest-url",
        default=DEFAULT_INGEST_URL,
        help="Full BetterStack ingest URL (overrides host+token). Reads BETTERSTACK_LOCAL_INGEST_URL or BETTERSTACK_INGEST_URL from env if not passed",
    )
    p.add_argument(
        "--ingest-host",
        default=DEFAULT_INGEST_HOST,
        help="BetterStack ingest host (used with --source-token). Reads BETTERSTACK_LOCAL_INGEST_HOST or BETTERSTACK_INGEST_HOST from env if not passed",
    )
    p.add_argument(
        "--source-token",
        default=DEFAULT_SOURCE_TOKEN,
        help="BetterStack source token. Reads BETTERSTACK_LOCAL_SOURCE_TOKEN or BETTERSTACK_SOURCE_TOKEN from env if not passed",
    )
    p.add_argument(
        "--retries", type=int, default=2, help="Number of retries on failure"
    )
    p.add_argument(
        "--retry-delay", type=float, default=1.0, help="Seconds between retries"
    )
    args = p.parse_args()

    ingest_url = build_ingest_url(args.ingest_url, args.ingest_host, args.source_token)

    if not ingest_url:
        logging.error(
            "No ingest URL configured. Set BETTERSTACK_LOCAL_INGEST_URL (preferred) or BETTERSTACK_INGEST_URL, or set BETTERSTACK_LOCAL_INGEST_HOST + BETTERSTACK_LOCAL_SOURCE_TOKEN (preferred) or their global equivalents, or pass args."
        )
        p.print_help()
        return 2

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )

    last_exc = None
    metrics_auth = os.environ.get("METRICS_AUTH_TOKEN")
    for attempt in range(0, args.retries + 1):
        try:
            logging.info("Fetching metrics from %s", args.metrics_url)
            payload = fetch_metrics(args.metrics_url, auth_token=metrics_auth)

            logging.info(
                "Pushing metrics to %s (bytes=%d)",
                ingest_url,
                len(payload.encode("utf-8")),
            )
            resp = push_metrics(ingest_url, payload)
            logging.info(
                "Push response: %s %s", resp.status_code, resp.text.strip()[:200]
            )

            if 200 <= resp.status_code < 300:
                logging.info("Push accepted")
                return 0
            else:
                logging.warning("Unexpected status code %s", resp.status_code)
                # If the push was unauthorized and we have a source token, retry
                # sending the token in an Authorization header which some ingest
                # endpoints accept.
                if resp.status_code == 401 and args.source_token:
                    try:
                        logging.info(
                            "401 received; retrying push with Authorization header"
                        )
                        resp2 = push_metrics_with_auth_header(
                            ingest_url, payload, args.source_token
                        )
                        logging.info(
                            "Header retry response: %s %s",
                            resp2.status_code,
                            resp2.text.strip()[:200],
                        )
                        if 200 <= resp2.status_code < 300:
                            logging.info("Push accepted (via header)")
                            return 0
                        last_exc = RuntimeError(
                            f"Bad status {resp2.status_code}: {resp2.text}"
                        )
                    except Exception as exc:
                        logging.exception("Header retry failed: %s", exc)
                        last_exc = exc
                else:
                    last_exc = RuntimeError(
                        f"Bad status {resp.status_code}: {resp.text}"
                    )
        except Exception as exc:
            logging.exception("Push attempt failed: %s", exc)
            last_exc = exc

        if attempt < args.retries:
            logging.info(
                "Retrying in %ss... (attempt %d/%d)",
                args.retry_delay,
                attempt + 1,
                args.retries,
            )
            time.sleep(args.retry_delay)

    logging.error("All attempts failed")
    if last_exc:
        logging.error("Last error: %s", str(last_exc))
    return 1


if __name__ == "__main__":
    sys.exit(main())
