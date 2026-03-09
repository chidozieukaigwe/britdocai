import os
import time
import re
import requests
import pytest

pytestmark = pytest.mark.true_e2e


BASE_URL = os.getenv("API_URL", "http://test-api:8000") + "/api/auth"
MAILDEV_API = os.getenv("MAILDEV_API_URL", "http://maildev:1080")


def scrape_metrics():
    resp = requests.get(f"{os.getenv('API_URL','http://test-api:8000')}/metrics", timeout=10)
    resp.raise_for_status()
    return resp.text


def find_metric_value(metrics_text: str, metric_name: str, label_filter: str = None) -> int:
    # Simple parser for prometheus text format lines like: metric{label="value"} 123
    pattern = rf"^{re.escape(metric_name)}(?:{{{label_filter}}})?\s+(\d+)" if label_filter else rf"^{re.escape(metric_name)}.*\s+(\d+)"
    for line in metrics_text.splitlines():
        m = re.match(pattern, line)
        if m:
            return int(m.group(1))
    return 0


def poll_maildev_for_token(recipient_email: str, timeout: int = 30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = requests.get(f"{MAILDEV_API}/email", timeout=5)
            if r.status_code == 200:
                emails = r.json()
                for e in emails:
                    # check recipients
                    to_addrs = [t.get('address') for t in e.get('to', []) if t.get('address')]
                    if recipient_email in to_addrs:
                        # search for token in text or html
                        body = e.get('text') or e.get('html') or ''
                        m = re.search(r"token=([A-Za-z0-9_\-\.]+)", body)
                        if m:
                            return m.group(1)
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError("Verification email not found in MailDev")


def unique_email():
    return f"true_e2e_metrics_{int(time.time()*1000)}@example.com"


def test_auth_metrics_increment():
    email = unique_email()
    password = "TestPass123!"

    # scrape metrics before
    before = scrape_metrics()
    before_success = find_metric_value(before, 'auth_requests_total', 'outcome="success"')

    # register user
    register_payload = {
        "email": email,
        "password": password,
        "full_name": "Metrics Test User",
        "role": "end_user"
    }
    r = requests.post(f"{BASE_URL}/register", json=register_payload, timeout=10)
    assert r.status_code == 201

    # fetch token from MailDev and verify
    token = poll_maildev_for_token(email, timeout=30)
    assert token

    vresp = requests.post(f"{BASE_URL}/verify-email", json={"token": token}, timeout=10)
    assert vresp.status_code in (200, 201)

    # login
    lresp = requests.post(f"{BASE_URL}/login", json={"email": email, "password": password}, timeout=10)
    assert lresp.status_code == 200

    # scrape metrics after
    after = scrape_metrics()
    after_success = find_metric_value(after, 'auth_requests_total', 'outcome="success"')

    assert after_success >= before_success + 1
