"""Local provider settings. Never execute shell expressions or log key values."""
import json
import os
import socket
from pathlib import Path
from urllib import error, request

import zynt

ENV = Path(__file__).resolve().parents[3] / ".env"
KEYS = ("ZYNT_API_KEY", "BETTERCONTACT_API_KEY")


def settings(path=ENV):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().partition("=")
            name = name.strip()
            if sep and name in KEYS:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                    value = value[1:-1]
                values[name] = value
    return {name: os.getenv(name) or values.get(name, "") for name in KEYS}


def forbidden_reason(exc):
    """Classify a denial without printing provider messages or request headers."""
    headers = exc.headers or {}
    if headers.get("cf-mitigated", "").lower() == "challenge":
        return "browser challenge"
    kind = headers.get("Content-Type", "").lower()
    if "html" in kind:
        return "HTML denial page"
    if "json" not in kind:
        return "unspecified denial"
    try:
        body = json.loads(exc.read(8192))
    except (ValueError, OSError):
        return "unreadable JSON denial"
    if not isinstance(body, dict):
        return "JSON denial"
    message = " ".join(str(body.get(k, "")) for k in ("error", "message", "detail")).lower()
    for reason, words in (
        ("credential rejected", ("invalid api key", "invalid_api_key", "revoked key", "missing api key")),
        ("plan restriction", ("upgrade", "subscription", "paid plan")),
        ("IP restriction", ("ip address", "ip whitelist", "ip allowlist")),
        ("access restriction", ("permission", "access denied", "not authorized")),
    ):
        if any(word in message for word in words):
            return reason
    return "JSON denial"


def check(keys):
    checks = [
        ("Zynt", KEYS[0], "https://app.getzynt.com/api/v1/health", "Authorization", "Bearer "),
        ("BetterContact account", KEYS[1], "https://app.bettercontact.rocks/api/v2/account", "X-API-Key", ""),
    ]
    statuses = {}
    for provider, name, url, header, prefix in checks:
        if not keys[name]:
            statuses[provider] = "missing key"
            continue
        try:
            req = request.Request(url, headers={header: prefix + keys[name]})
            with zynt.HTTP.open(req, timeout=10) as response:
                data = json.load(response)
            valid = isinstance(data, dict) and bool(data) and not data.get("error")
            if provider == "Zynt":
                valid = valid and data.get("status") == "ok"
            else:
                valid = valid and data.get("success") is not False
            statuses[provider] = "ok" if valid else "unexpected response"
        except error.HTTPError as exc:
            with exc:
                statuses[provider] = f"HTTP {exc.code}"
                if exc.code == 403:
                    statuses[provider] += f" ({forbidden_reason(exc)})"
        except error.URLError as exc:
            statuses[provider] = "DNS unavailable" if isinstance(exc.reason, socket.gaierror) else "connection failed"
        except (OSError, ValueError):
            statuses[provider] = "connection or response error"
    print(json.dumps({**statuses, "BetterContact profile": "not tested"}))
    return 0 if all(value == "ok" for value in statuses.values()) else 1
