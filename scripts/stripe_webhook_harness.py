#!/usr/bin/env python3
"""
Simple harness to post a Stripe webhook-like event to the local API and poll invoices until status changes.

Usage:
  API_BASE=http://localhost:8000 API_TOKEN=BearerToken STRIPE_WEBHOOK_SECRET=whsec_... INVOICE_NUMBER=INV-12345 python3 scripts/stripe_webhook_harness.py

Environment variables:
  API_BASE - base URL for the API (default: http://localhost:8000)
  INVOICE_NUMBER - invoice_number to target (if omitted, script will post a generated invoice.payment_succeeded event with invoice_number)
  TIMEOUT - seconds to wait for invoice to reach expected status (default 30)
  POLL_INTERVAL - seconds between polls (default 2)
  EXPECTED_STATUS - expected final status (default: paid)
  API_TOKEN - optional bearer token used to authenticate polling requests (Authorization: Bearer <token>)
  STRIPE_WEBHOOK_SECRET - optional secret used to sign the webhook payload (if provided, the script generates a Stripe-Signature header)
  WEBHOOK_PATH - path for webhook route (default: /api/v1/business/webhooks/stripe)
  INVOICES_PATH - path for invoices listing (default: /api/v1/business/billing/my-invoices)

Notes:
- Some environments require the invoices endpoint to be authenticated; provide API_TOKEN to include an Authorization header while polling.
- If STRIPE_WEBHOOK_SECRET is provided the script will sign the payload using the same header format Stripe uses (t=...,v1=...);
  otherwise the webhook will be posted without a signature header (test-mode).

This script is intended for CI/local harness usage where STRIPE_WEBHOOK_SECRET may be set in the app (test-mode) or not. It posts a permissive JSON payload to the webhook endpoint and then polls the invoices endpoint until the invoice status changes to the expected status.
"""
import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from typing import Optional

import requests

from ocr_engine.utils.secrets import read_secret

API_BASE = os.getenv("API_BASE", "http://localhost:8000").rstrip("/")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "/api/v1/business/webhooks/stripe")
INVOICES_PATH = os.getenv("INVOICES_PATH", "/api/v1/business/billing/my-invoices")
INVOICE_NUMBER = os.getenv("INVOICE_NUMBER")
TIMEOUT = int(os.getenv("TIMEOUT", "30"))
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL", "2"))
EXPECTED_STATUS = os.getenv("EXPECTED_STATUS", "paid")
API_TOKEN = os.getenv("API_TOKEN")
# Prefer Docker secret (JSON array or single) then env var for webhook secret
_wh = (
    read_secret("stripe_webhook_secrets", as_json=True)
    or read_secret("STRIPE_WEBHOOK_SECRET")
    or os.getenv("STRIPE_WEBHOOK_SECRET")
)
if isinstance(_wh, list) and _wh:
    STRIPE_WEBHOOK_SECRET = _wh[0]
else:
    STRIPE_WEBHOOK_SECRET = _wh

WEBHOOK_URL = f"{API_BASE}{WEBHOOK_PATH}"
INVOICES_URL = f"{API_BASE}{INVOICES_PATH}"


def make_payload(invoice_number: str, user_id: Optional[str] = None) -> dict:
    # Minimal representative Stripe invoice.payment_succeeded payload
    return {
        "id": f"evt_{uuid.uuid4().hex}",
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": f"pi_{uuid.uuid4().hex}",
                "number": invoice_number,
                "metadata": {"invoice_number": invoice_number, "user_id": user_id},
            }
        },
    }


def make_stripe_signature_header(payload_bytes: bytes, secret: str) -> str:
    # Follow Stripe's simple signing scheme: t=<timestamp>,v1=<hex HMAC SHA256>
    ts = str(int(time.time()))
    signed_payload = ts.encode("utf-8") + b"." + payload_bytes
    sig = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def post_webhook(payload: dict) -> requests.Response:
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if STRIPE_WEBHOOK_SECRET:
        try:
            sig_header = make_stripe_signature_header(data, STRIPE_WEBHOOK_SECRET)
            headers["Stripe-Signature"] = sig_header
        except Exception as e:
            print(f"Failed to generate Stripe signature header: {e}")
    try:
        return requests.post(WEBHOOK_URL, data=data, headers=headers, timeout=10)
    except Exception:
        raise


def poll_invoices_for(invoice_number: str, timeout: int = TIMEOUT) -> bool:
    deadline = time.time() + timeout
    headers = {}
    if API_TOKEN:
        # allow API_TOKEN to be a raw token or a full "Bearer <token>" value
        token_value = API_TOKEN
        if not token_value.lower().startswith("bearer "):
            token_value = f"Bearer {token_value}"
        headers["Authorization"] = token_value
    while time.time() < deadline:
        try:
            r = requests.get(INVOICES_URL, headers=headers or None, timeout=10)
            r.raise_for_status()
            data = r.json()
            invoices = data.get("invoices") or []
            for inv in invoices:
                if inv.get("invoice_number") == invoice_number:
                    status = inv.get("status")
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
        print(
            f"Invoice {invoice_number} did not reach status {EXPECTED_STATUS} in {TIMEOUT}s"
        )
        sys.exit(1)
    print(f"Invoice {invoice_number} reached status {EXPECTED_STATUS}")
    sys.exit(0)


if __name__ == "__main__":
    main()
