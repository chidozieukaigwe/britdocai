#!/usr/bin/env python3
"""Bootstrap Sentry alert rules (scaffold)

This script provides a safe scaffold to list existing Sentry alert rules
and to create simple metric/issue alert templates. It intentionally avoids
making destructive changes by default; use `--apply` to create/update rules.

Environment variables expected:
 - SENTRY_API_TOKEN  (token with `project:write` or `org:write` scopes)
 - SENTRY_ORG_SLUG
 - SENTRY_PROJECT_SLUG (for issue/project-level rules)

See: https://docs.sentry.io/api/alerts/ for API details.
"""

import os
import sys
import argparse
import json
from typing import Any, Dict

import requests

API_BASE = "https://sentry.io/api/0"


def headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def list_metric_alerts(org: str, token: str) -> Any:
    url = f"{API_BASE}/organizations/{org}/metric-alerts/"
    r = requests.get(url, headers=headers(token))
    r.raise_for_status()
    return r.json()


def list_issue_alerts(org: str, project: str, token: str) -> Any:
    url = f"{API_BASE}/projects/{org}/{project}/rules/"
    r = requests.get(url, headers=headers(token))
    r.raise_for_status()
    return r.json()


def sample_metric_alert_payload() -> Dict[str, Any]:
    # NOTE: This is a template. Fill detection/aggregations per your metrics.
    return {
        "name": "Billing failure rate spike",
        "query": "transaction.duration:>0",
        "aggregations": [
            {"metric": "payment_attempts_total", "op": "sum", "field": "value"}
        ],
        "environment": None,
        "triggers": [
            {"label": "critical", "threshold_type": "above", "alert_threshold": 5}
        ],
        "projects": [],
    }


def create_metric_alert(org: str, token: str, payload: Dict[str, Any]) -> Any:
    url = f"{API_BASE}/organizations/{org}/metric-alerts/"
    r = requests.post(url, headers=headers(token), data=json.dumps(payload))
    r.raise_for_status()
    return r.json()


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Apply changes (create rules).")
    args = ap.parse_args(argv)

    token = os.getenv("SENTRY_API_TOKEN")
    org = os.getenv("SENTRY_ORG_SLUG")
    project = os.getenv("SENTRY_PROJECT_SLUG")

    if not token or not org or not project:
        print("Please set SENTRY_API_TOKEN, SENTRY_ORG_SLUG, and SENTRY_PROJECT_SLUG environment variables.")
        sys.exit(2)

    print("Listing existing metric alerts (org)")
    try:
        metrics = list_metric_alerts(org, token)
        print(json.dumps(metrics, indent=2)[:8000])
    except Exception as e:
        print("Failed to list metric alerts:", e)

    print("\nListing project issue rules (project)")
    try:
        rules = list_issue_alerts(org, project, token)
        print(json.dumps(rules, indent=2)[:8000])
    except Exception as e:
        print("Failed to list project rules:", e)

    # Load templates from deploy/observability
    templates_dir = os.path.join(os.path.dirname(__file__), "..", "deploy", "observability")
    templates_dir = os.path.normpath(templates_dir)
    templates = []
    if os.path.isdir(templates_dir):
        for fn in os.listdir(templates_dir):
            if fn.endswith('.json'):
                path = os.path.join(templates_dir, fn)
                try:
                    with open(path, 'r') as fh:
                        templates.append(json.load(fh))
                except Exception as e:
                    print(f"Failed to load template {path}: {e}")

    if not templates:
        template = sample_metric_alert_payload()
        print("\nNo templates found; showing sample metric alert payload (template):")
        print(json.dumps(template, indent=2))
    else:
        print(f"Found {len(templates)} templates in {templates_dir}")

    # Process templates
    for tpl in templates:
        ttype = tpl.get('type')
        name = tpl.get('name')
        print('\nTemplate:', name, 'type=', ttype)
        try:
            if ttype == 'metric':
                # Check existing metric alerts by name
                existing = list_metric_alerts(org, token)
                match = None
                for ex in existing:
                    if ex.get('name') == name:
                        match = ex
                        break
                if match:
                    print('Metric alert exists:', match.get('id'))
                    if args.apply:
                        url = f"{API_BASE}/organizations/{org}/metric-alerts/{match.get('id')}/"
                        print('Updating metric alert via PUT', url)
                        r = requests.put(url, headers=headers(token), data=json.dumps(tpl))
                        if r.status_code // 100 == 2:
                            print('Updated metric alert', r.json().get('id'))
                        else:
                            print('Failed to update metric alert', r.status_code, r.text)
                else:
                    print('Metric alert not found; will create' if args.apply else 'Metric alert would be created (dry-run)')
                    if args.apply:
                        res = create_metric_alert(org, token, tpl)
                        print('Created metric alert', res.get('id'))
            elif ttype == 'issue':
                if not project:
                    print('Skipping issue rule template; SENTRY_PROJECT_SLUG not provided')
                    continue
                existing_rules = list_issue_alerts(org, project, token)
                match = None
                for ex in existing_rules:
                    if ex.get('name') == name:
                        match = ex
                        break
                if match:
                    print('Issue alert exists:', match.get('id'))
                    if args.apply:
                        url = f"{API_BASE}/projects/{org}/{project}/rules/{match.get('id')}/"
                        print('Updating issue alert via PUT', url)
                        r = requests.put(url, headers=headers(token), data=json.dumps(tpl))
                        if r.status_code // 100 == 2:
                            print('Updated issue alert', r.json().get('id'))
                        else:
                            print('Failed to update issue alert', r.status_code, r.text)
                else:
                    print('Issue alert not found; will create' if args.apply else 'Issue alert would be created (dry-run)')
                    if args.apply:
                        url = f"{API_BASE}/projects/{org}/{project}/rules/"
                        r = requests.post(url, headers=headers(token), data=json.dumps(tpl))
                        if r.status_code // 100 == 2:
                            print('Created issue alert', r.json().get('id'))
                        else:
                            print('Failed to create issue alert', r.status_code, r.text)
            else:
                print('Unknown template type:', ttype)
        except Exception as e:
            print('Error processing template', name, e)


if __name__ == "__main__":
    main(sys.argv[1:])
