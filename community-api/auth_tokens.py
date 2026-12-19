"""Cryptographically secure primitives for one-time account tokens.

Raw tokens are returned only to the caller that must deliver them to the user.
Persist only the SHA-256 digest; never log or store the raw value.
"""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OneTimeToken:
    raw: str
    digest: str


def create_one_time_token() -> OneTimeToken:
    """Create a URL-safe token backed by 256 bits of cryptographic entropy."""
    raw = secrets.token_urlsafe(32)
    return OneTimeToken(raw=raw, digest=digest_one_time_token(raw))


def digest_one_time_token(raw: str) -> str:
    """Return the lowercase SHA-256 hex digest for a high-entropy token."""
    if not isinstance(raw, str) or not raw:
        raise ValueError("Token must be a non-empty string")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def token_digest_matches(raw: str, expected_digest: str) -> bool:
    """Constant-time comparison of a presented token with its stored digest."""
    if not isinstance(expected_digest, str) or len(expected_digest) != 64:
        return False
    try:
        actual = digest_one_time_token(raw)
    except (TypeError, ValueError):
        return False
    return secrets.compare_digest(actual, expected_digest.lower())
