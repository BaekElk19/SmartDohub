"""Secret redaction helpers for WeChat transport, errors, and snapshots."""
from __future__ import annotations

import re
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


REDACTED = "[REDACTED]"
SENSITIVE_QUERY_FIELDS = frozenset({
    "access_token",
    "auth",
    "authorization",
    "cookie",
    "key",
    "password",
    "proxy_password",
    "session",
    "sessionid",
    "token",
})


def redact_url(value: str) -> str:
    text = str(value or "")
    try:
        parsed = urlsplit(text)
    except ValueError:
        return redact_text(text)
    if not parsed.query:
        return text
    query = [
        (key, REDACTED if key.lower() in SENSITIVE_QUERY_FIELDS else item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


def redact_text(value: Any, secrets: Iterable[str] = ()) -> str:
    text = str(value or "")
    for secret in sorted({str(item) for item in secrets if item}, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    text = re.sub(
        r"(?i)(authorization|cookie|proxy-authorization)(\s*[:=]\s*)([^\s,;]+(?:[;][^\r\n]*)?)",
        rf"\1\2{REDACTED}",
        text,
    )
    text = re.sub(
        r"(?i)([?&](?:access_token|auth|key|password|proxy_password|session|sessionid|token)=)[^&#\s]+",
        rf"\1{REDACTED}",
        text,
    )
    return text


def redact_structure(value: Any, secrets: Iterable[str] = ()) -> Any:
    secret_values = tuple(str(item) for item in secrets if item)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            name = str(key)
            if name.lower() in SENSITIVE_QUERY_FIELDS:
                result[name] = REDACTED
            else:
                result[name] = redact_structure(item, secret_values)
        return result
    if isinstance(value, list):
        return [redact_structure(item, secret_values) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_structure(item, secret_values) for item in value)
    if isinstance(value, str):
        redacted = redact_text(value, secret_values)
        return redact_url(redacted) if "://" in redacted else redacted
    return value
