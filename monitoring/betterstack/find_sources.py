#!/usr/bin/env python3
"""Query BetterStack Telemetry API for push-capable sources and print matches.

Usage: python monitoring/betterstack/find_sources.py
"""
import json
import os
import re
import sys
import urllib.request


def read_api_key(env=".env"):
    if not os.path.exists(env):
        return None
    with open(env) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"BETTERSTACK_API_KEY=(.*)", line)
            if m:
                v = m.group(1).strip()
                if (v.startswith('"') and v.endswith('"')) or (
                    v.startswith("'") and v.endswith("'")
                ):
                    v = v[1:-1]
                return v
    return None


def main():
    key = read_api_key()
    if not key:
        print("ERROR: BETTERSTACK_API_KEY not found in .env", file=sys.stderr)
        return 2
    url = "https://telemetry.betterstack.com/api/v1/sources?page=1&per_page=500"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            print(f"HTTP {resp.status} {resp.reason}", file=sys.stderr)
            # Print a short excerpt of the body for debugging
            snippet = raw[:1024].decode("utf-8", errors="replace")
            print("RESPONSE_SNIPPET:", snippet, file=sys.stderr)
            # Try to parse JSON
            data = json.loads(raw)
    except Exception as e:
        print("ERROR: telemetry API request failed:", e, file=sys.stderr)
        return 3

    needle = "britdocai-api-prod-prometheus_push"
    matches = []
    candidates = []
    for s in data.get("data", []):
        sid = s.get("id")
        attrs = s.get("attributes", {}) or {}
        name = attrs.get("name") or ""
        host = attrs.get("ingesting_host")
        token = attrs.get("token")
        platform = attrs.get("platform")
        entry = {
            "id": sid,
            "name": name,
            "host": host,
            "token": token,
            "platform": platform,
        }
        if name.lower() == needle.lower():
            matches.append(entry)
        if host and token:
            candidates.append(entry)

    out = {"matches": matches, "candidates": candidates}
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
