"""Shared pieces for the two platform clients."""
import json
from dataclasses import dataclass, field

import requests

HTTP_TIMEOUT = 20


@dataclass
class ExclusionResult:
    status: str  # success | mock_success | failed | skipped
    detail: str = ""
    request_summary: dict = field(default_factory=dict)
    response_excerpt: str = ""


class PlatformError(RuntimeError):
    pass


def redact(obj):
    """Copy of a request description with anything secret-looking removed,
    safe to store in the audit log."""
    secret_words = ("token", "secret", "authorization", "developer-token", "password")
    if isinstance(obj, dict):
        return {k: ("[redacted]" if any(w in k.lower() for w in secret_words) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def excerpt(resp_or_text, limit=1500):
    text = resp_or_text if isinstance(resp_or_text, str) else getattr(resp_or_text, "text", "")
    return (text or "")[:limit]


def http(method, url, **kwargs):
    kwargs.setdefault("timeout", HTTP_TIMEOUT)
    return requests.request(method, url, **kwargs)


def dumps(obj):
    return json.dumps(obj, default=str)
