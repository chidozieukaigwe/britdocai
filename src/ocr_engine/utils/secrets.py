import os
import json


def read_secret(name: str, as_json: bool = False):
    """Read a secret from Docker secrets path `/run/secrets/<name>`.

    Falls back to environment variable `NAME` (uppercased) if the secret
    file is not present. If `as_json` is True, attempt to parse the secret as
    JSON and return the parsed value.
    """
    path = f"/run/secrets/{name}"
    raw = None
    try:
        with open(path, "r") as f:
            raw = f.read().strip()
    except FileNotFoundError:
        raw = os.getenv(name.upper())

    if raw is None or raw == "":
        return None

    if as_json:
        try:
            return json.loads(raw)
        except Exception:
            return raw

    return raw
