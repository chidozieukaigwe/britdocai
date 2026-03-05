import os
import json


def read_secret(name: str, as_json: bool = False):
    """Read a secret from Docker secrets path `/run/secrets/<name>`.

    Falls back to environment variable `NAME` (uppercased) if the secret
    file is not present. If `as_json` is True, attempt to parse the secret as
    JSON and return the parsed value.
    """
    # Try multiple common filename variants to accommodate different deploy naming
    candidates = [name, name.lower(), name.upper()]
    raw = None
    for cand in candidates:
        path = f"/run/secrets/{cand}"
        try:
            with open(path, "r") as f:
                raw = f.read().strip()
                break
        except FileNotFoundError:
            continue

    # Fallback to environment variable using uppercased name
    if raw is None:
        raw = os.getenv(name.upper())

    if raw is None or raw == "":
        return None

    if as_json:
        try:
            return json.loads(raw)
        except Exception:
            return raw

    return raw
