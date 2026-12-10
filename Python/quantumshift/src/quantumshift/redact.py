"""Redaction of secrets from evidence snippets and log output."""

from __future__ import annotations

import re

_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(
        r"""(?ix)
        (?P<k>(?:api[_-]?key|secret|token|passw(?:or)?d|passwd|auth|bearer|private[_-]?key)
        [\w-]*\s*[=:]\s*)
        (?P<q>['"])(?P<v>[^'"]+)(?P=q)"""
    ),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"""(?P<q>['"])[A-Za-z0-9+/=_-]{32,}(?P=q)"""),
]

MAX_EVIDENCE_LEN = 200


def redact(text: str, max_len: int = MAX_EVIDENCE_LEN) -> str:
    """Replace likely secrets with [REDACTED] and trim to a short single-line snippet."""
    out = text
    out = _PATTERNS[0].sub("[REDACTED PRIVATE KEY]", out)
    out = _PATTERNS[1].sub(lambda m: f"{m.group('k')}[REDACTED]", out)
    out = _PATTERNS[2].sub("[REDACTED]", out)
    out = _PATTERNS[3].sub("[REDACTED]", out)
    out = _PATTERNS[4].sub("[REDACTED]", out)
    out = " ".join(out.split())
    if len(out) > max_len:
        out = out[: max_len - 1] + "…"
    return out
