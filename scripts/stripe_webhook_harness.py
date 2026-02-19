#!/usr/bin/env python3
"""
Simple harness to post a Stripe webhook-like event to the local API and poll invoices until status changes.

Usage:
  API_BASE=http://localhost:8000 INVOICE_NUMBER=INV-12345 python3 scripts/stripe_webhook_harness.py

Environment variables:
  API_BASE - base URL for the API (default: http://localhost:8000)
  INVOICE_NUMBER - invoice_number to target (if omitted, script will post a generated invoice.payment_succeeded event with invoice_number)
  TIMEOUT - seconds to wait for invoice to reach expected status (default 30)
  POLL_INTERVAL - seconds between polls (default 2)
  EXPECTED_STATUS - expected final status (default: paid)

This script is intended for CI/local harness usage where STRIPE_WEBHOOK_SECRET is not set in the app (test-mode). It posts a permissive JSON payload to /api/v1/business/webhooks/stripe and then polls /api/v1/business/billing/my-invoices.
"""
import os
import sys
import time
import json
import uuid
from typing import Optional

import requests

API_BASE = os.getenv('API_BASE', 'http://localhost:8000')
INVOICE_NUMBER = os.getenv('INVOICE_NUMBER')
TIMEOUT = int(os.getenv('TIMEOUT', '30'))
POLL_INTERVAL = float(os.getenv('POLL_INTERVAL', '2'))
EXPECTED_STATUS = os.getenv('EXPECTED_STATUS', 'paid')

WEBHOOK_URL = f"{API_BASE.rstrip('/')}/api/v1/business/webhooks/stripe"
INVOICES_URL = f"{API_BASE.rstrip('/')}/api/v1/business/billing/my-invoices"


def make_payload(invoice_number: str, user_id: Optional[str] = None) -> dict:
    return {
        "id": f"evt_{uuid.uuid4().hex}",
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": f"pi_{uuid.uuid4().hex}",
                "number": invoice_number,
                "metadata": {"invoice_number": invoice_number, "user_id": user_id},
            }
        }
    }


def post_webhook(payload: dict) -> requests.Response:
    headers = {"Content-Type": "application/json"}
    return requests.post(WEBHOOK_URL, data=json.dumps(payload), headers=headers, timeout=10)


def poll_invoices_for(invoice_number: str, timeout: int = TIMEOUT) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(INVOICES_URL, timeout=10)
            r.raise_for_status()
            data = r.json()
            invoices = data.get('invoices') or []
            for inv in invoices:
                if inv.get('invoice_number') == invoice_number:
                    status = inv.get('status')
                    print(f"Found invoice {invoice_number} status={status}")
                    return status == EXPECTED_STATUS
        except Exception as e:
            print(f"Polling error: {e}")
        time.sleep(POLL_INTERVAL)
    return False


def main():
    invoice_number = INVOICE_NUMBER or f"INV-{uuid.uuid4().hex[:8].upper()}"
    payload = make_payload(invoice_number)

    print(f"Posting webhook to {WEBHOOK_URL} for invoice {invoice_number}")
    try:
        r = post_webhook(payload)
        print(f"POST {r.status_code} {r.text}")
        if r.status_code >= 400:
            print("Webhook post returned error; aborting")
            sys.exit(2)
    except Exception as e:
        print(f"Failed to post webhook: {e}")
        sys.exit(3)

    print(f"Polling invoices for status '{EXPECTED_STATUS}' up to {TIMEOUT}s...")
    ok = poll_invoices_for(invoice_number, timeout=TIMEOUT)
    if not ok:
        print(f"Invoice {invoice_number} did not reach status {EXPECTED_STATUS} in {TIMEOUT}s")
        sys.exit(1)
    print(f"Invoice {invoice_number} reached status {EXPECTED_STATUS}")
    sys.exit(0)


if __name__ == '__main__':
    main()

