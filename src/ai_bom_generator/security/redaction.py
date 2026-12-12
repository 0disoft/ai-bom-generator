from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote_plus


_SENSITIVE_KEY_NAMES = {
    "access_key",
    "access_token",
    "api_key",
    "authorization",
    "client_secret",
    "credential",
    "credentials",
    "identity_token",
    "id_token",
    "key",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "token",
}
_ASSIGNMENT_KEYS = "|".join(
    re.escape(name).replace("_", "[-_]?") for name in sorted(_SENSITIVE_KEY_NAMES)
)


_QUERY_FIELD = re.compile(r"[?&]([^?&#=\s]+)=([^&#\s]+)")
_URI_USERINFO = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^/\s:@]*:[^/\s@]+@")
SECRET_PATTERNS = [
    _URI_USERINFO,
    re.compile(rf"(?i)\b((?:{_ASSIGNMENT_KEYS})=)[^&\s]+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL),
    re.compile(r"(?i)\b(?:(?:gh[pousr]|github_pat)_|(?:ghp|gho|github_pat|sk|sk-proj)-)[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bya29\.[A-Za-z0-9_\-]{20,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bxox(?:a|b|p|r)-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
]

class Redactor:
    def __init__(self, mode: str) -> None:
        if mode not in {"strict", "off"}:
            raise ValueError(f"Unsupported redaction mode: {mode}")
        self.mode = mode
        self._key_decisions: dict[str, bool] = {}

    def redact_text(self, value: str) -> str:
        if self.mode == "off":
            return value
        redacted = value
        for pattern in SECRET_PATTERNS:
            # Avoid scanning every possible URI scheme start in long hashes.
            if pattern is _URI_USERINFO and ("://" not in redacted or "@" not in redacted):
                continue
            redacted = pattern.sub(_mask_match, redacted)
        if "=" in redacted and ("?" in redacted or "&" in redacted):
            redacted = _QUERY_FIELD.sub(_mask_query_field, redacted)
        return redacted

    def redact_key_value(self, key: str, value: Any) -> Any:
        if self.mode == "off":
            return value
        sensitive = self._key_decisions.get(key)
        if sensitive is None:
            sensitive = _is_sensitive_key(key)
            if len(key) <= 128 and len(self._key_decisions) < 256:
                self._key_decisions[key] = sensitive
        if sensitive:
            return "REDACTED"
        return self.redact_json(value)

    def redact_json(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, list):
            return [self.redact_json(item) for item in value]
        if isinstance(value, tuple):
            return [self.redact_json(item) for item in value]
        if isinstance(value, dict):
            return {key: self.redact_key_value(str(key), item) for key, item in value.items()}
        return value


def _mask_query_field(match: re.Match[str]) -> str:
    if _is_sensitive_key(unquote_plus(match.group(1))):
        return match.group(0)[:match.start(2) - match.start()] + "REDACTED"
    return match.group(0)


def _mask_match(match: re.Match[str]) -> str:
    if match.lastindex:
        return match.group(1) + "REDACTED"
    return "REDACTED"


def _is_sensitive_key(key: str) -> bool:
    if _matches_sensitive_name(key):
        return True
    # Also preserve word boundaries before case folding, including acronym prefixes.
    words = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", key)
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", words)
    return words != key and _matches_sensitive_name(words)


def _matches_sensitive_name(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
    if normalized in _SENSITIVE_KEY_NAMES:
        return True
    parts = [part for part in normalized.split("_") if part]
    if not parts:
        return False
    if parts[-1] in {"token", "secret", "password", "credential", "credentials"}:
        return True
    return normalized.endswith("_api_key") or normalized.endswith("_access_key") or normalized.endswith("_private_key")
