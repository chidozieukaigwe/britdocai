#!/usr/bin/env python3
"""Bootstrap Sentry alert rules (scaffold)

This script provides a safe scaffold to list existing Sentry alert rules
and to create simple metric/issue alert templates. It intentionally avoids
making destructive changes by default; use `--apply` to create/update rules.

Environment variables expected:
 - SENTRY_API_TOKEN  (token with `project:write` or `org:write` scopes)
 - SENTRY_ORG_SLUG (optional - if unset the script will attempt to infer one)
 - SENTRY_PROJECT_SLUG (optional - used for project-level issue rules)

See: https://docs.sentry.io/api/alerts/ for API details.
"""

import os
import sys
import argparse
import json
from typing import Any, Dict, List, Optional

import requests

API_BASE = "https://sentry.io/api/0"


def headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def list_metric_alerts(org: str, token: str) -> Any:
    # Use Sentry's alert-rules endpoint which accepts org id or slug
    url = f"{API_BASE}/organizations/{org}/alert-rules/"
    r = requests.get(url, headers=headers(token))
    r.raise_for_status()
    return r.json()


def list_issue_alerts(org: str, project: str, token: str) -> Any:
    url = f"{API_BASE}/projects/{org}/{project}/rules/"
    r = requests.get(url, headers=headers(token))
    r.raise_for_status()
    return r.json()


def get_default_org(token: str) -> Optional[str]:
    """Attempt to infer an org slug from the API token by listing accessible orgs.
    Returns the first org slug or None if it can't be determined."""
    url = f"{API_BASE}/organizations/"
    try:
        r = requests.get(url, headers=headers(token))
        r.raise_for_status()
        orgs = r.json()
        if isinstance(orgs, list) and len(orgs) > 0:
            return orgs[0].get('slug')
    except Exception:
        return None
    return None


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
    url = f"{API_BASE}/organizations/{org}/alert-rules/"
    r = requests.post(url, headers=headers(token), data=json.dumps(payload))
    r.raise_for_status()
    return r.json()


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Apply changes (create rules).")
    ap.add_argument("--apply-dashboards", action="store_true", help="Apply dashboard templates (create org dashboards).")
    args = ap.parse_args(argv)

    # Prefer SENTRY_ORG_TOKEN for org-level operations, and use SENTRY_API_TOKEN for project-level operations
    org_token = os.getenv("SENTRY_ORG_TOKEN") or os.getenv("SENTRY_API_TOKEN")
    api_token = os.getenv("SENTRY_API_TOKEN")
    org = os.getenv("SENTRY_ORG_SLUG")
    project = os.getenv("SENTRY_PROJECT_SLUG")

    if not api_token and not org_token:
        print("Please set SENTRY_API_TOKEN or SENTRY_ORG_TOKEN environment variable.")
        sys.exit(2)

    if not org:
        # If the user has set SENTRY_PROJECT_SLUG in .env, allow using it as the org slug
        project_env = os.getenv("SENTRY_PROJECT_SLUG")
        if project_env:
            print("SENTRY_ORG_SLUG not provided; using SENTRY_PROJECT_SLUG as org slug from .env")
            org = project_env
        else:
            print("SENTRY_ORG_SLUG not provided; attempting to infer from the API token.")
            org = get_default_org(token)
            if org:
                print(f"Inferred org slug: {org}")
            else:
                print("Could not infer org slug; metric-level operations will be skipped and may fail.")

    print("Listing existing metric alerts (org) if org available")
    metrics = []
    if org:
        try:
            metrics = list_metric_alerts(org, org_token)
            print(json.dumps(metrics, indent=2)[:8000])
        except Exception as e:
            print("Failed to list metric alerts:", e)
    else:
        print("Skipping metric alert listing because org slug is not available.")

    print("\nListing project issue rules (project) if project+org available")
    rules = []
    if org and project and api_token:
        try:
            rules = list_issue_alerts(org, project, api_token)
            print(json.dumps(rules, indent=2)[:8000])
        except Exception as e:
            print("Failed to list project rules:", e)
    else:
        print("Skipping project issue rules listing because SENTRY_PROJECT_SLUG, org, or API token is missing.")

    # Load templates from deploy/observability
    templates_dir = os.path.join(os.path.dirname(__file__), "..", "deploy", "observability")
    templates_dir = os.path.normpath(templates_dir)
    templates: List[Dict[str, Any]] = []
    dashboard_templates: List[Dict[str, Any]] = []
    if os.path.isdir(templates_dir):
        # load top-level templates
        for fn in os.listdir(templates_dir):
            if fn.endswith('.json'):
                path = os.path.join(templates_dir, fn)
                try:
                    with open(path, 'r') as fh:
                        templates.append(json.load(fh))
                except Exception as e:
                    print(f"Failed to load template {path}: {e}")
        # load dashboard templates from subdir if present
        dashboards_dir = os.path.join(templates_dir, 'dashboards')
        if os.path.isdir(dashboards_dir):
            for fn in os.listdir(dashboards_dir):
                if fn.endswith('.json'):
                    path = os.path.join(dashboards_dir, fn)
                    try:
                        with open(path, 'r') as fh:
                            dashboard_templates.append(json.load(fh))
                    except Exception as e:
                        print(f"Failed to load dashboard template {path}: {e}")

    if not templates:
        template = sample_metric_alert_payload()
        print("\nNo templates found; showing sample metric alert payload (template):")
        print(json.dumps(template, indent=2))
    else:
        print(f"Found {len(templates)} templates in {templates_dir}")
    if dashboard_templates:
        print(f"Found {len(dashboard_templates)} dashboard templates in {os.path.join(templates_dir,'dashboards')}")

    # Process templates
    for tpl in templates:
        ttype = tpl.get('type')
        name = tpl.get('name')
        print('\nTemplate:', name, 'type=', ttype)
        try:
            if ttype == 'metric':
                if not org:
                    print('Skipping metric template because org slug is not available')
                    continue
                # Check existing metric alerts by name
                existing = metrics if metrics else list_metric_alerts(org, org_token)
                match = None
                for ex in existing:
                    if ex.get('name') == name:
                        match = ex
                        break
                if match:
                    print('Metric alert exists:', match.get('id'))
                    if args.apply:
                        url = f"{API_BASE}/organizations/{org}/alert-rules/{match.get('id')}/"
                        print('Updating metric alert via PUT', url)
                        r = requests.put(url, headers=headers(org_token), data=json.dumps(tpl))
                        if r.status_code // 100 == 2:
                            print('Updated metric alert', r.json().get('id'))
                        else:
                            print('Failed to update metric alert', r.status_code, r.text)
                else:
                    print('Metric alert not found; will create' if args.apply else 'Metric alert would be created (dry-run)')
                    if args.apply:
                        res = create_metric_alert(org, org_token, tpl)
                        print('Created metric alert', res.get('id'))
            elif ttype == 'issue':
                if not project or not org or not api_token:
                    print('Skipping issue rule template; SENTRY_PROJECT_SLUG, org, or API token not provided')
                    continue
                existing_rules = rules if rules else list_issue_alerts(org, project, api_token)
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
                        r = requests.put(url, headers=headers(api_token), data=json.dumps(tpl))
                        if r.status_code // 100 == 2:
                            print('Updated issue alert', r.json().get('id'))
                        else:
                            print('Failed to update issue alert', r.status_code, r.text)
                else:
                    print('Issue alert not found; will create' if args.apply else 'Issue alert would be created (dry-run)')
                    if args.apply:
                        url = f"{API_BASE}/projects/{org}/{project}/rules/"
                        r = requests.post(url, headers=headers(api_token), data=json.dumps(tpl))
                        if r.status_code // 100 == 2:
                            print('Created issue alert', r.json().get('id'))
                        else:
                            print('Failed to create issue alert', r.status_code, r.text)
            else:
                print('Unknown template type:', ttype)
        except Exception as e:
            print('Error processing template', name, e)

    # Process dashboard templates (dry-run by default; apply with --apply-dashboards)
    for d in dashboard_templates:
        dname = d.get('name')
        print('\nDashboard template:', dname)
        try:
            if args.apply_dashboards:
                # Attempt to create an org dashboard via Sentry API
                if not org:
                    print('Skipping dashboard creation; org slug not available')
                    continue
                url = f"{API_BASE}/organizations/{org}/dashboards/"
                print('Creating dashboard via POST', url)
                r = requests.post(url, headers=headers(org_token), data=json.dumps(d))
                if r.status_code // 100 == 2:
                    print('Created dashboard', r.json().get('id'))
                else:
                    print('Failed to create dashboard', r.status_code, r.text)
            else:
                print('Dashboard would be created (dry-run)')
        except Exception as e:
            print('Error processing dashboard', dname, e)
        except Exception as e:
            print('Error processing template', name, e)


if __name__ == "__main__":
    main(sys.argv[1:])
