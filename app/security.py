"""Security utilities for OpsPilot AI — Phase 6.

Provides:
- Input sanitization against prompt injection
- Rate limiting per API key
- Security headers middleware
"""

from __future__ import annotations

import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional


# Prompt injection patterns — catch common injection attempts in report text
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+a", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"<\|?(system|assistant|user)\|?>", re.IGNORECASE),
    re.compile(r"```\s*(system|prompt)", re.IGNORECASE),
    re.compile(r"act\s+as\s+(if\s+you\s+are|a)", re.IGNORECASE),
    re.compile(r"forget\s+(everything|all)", re.IGNORECASE),
    re.compile(r"override\s+(your\s+)?instructions", re.IGNORECASE),
    re.compile(r"new\s+instruction[s]?\s*:", re.IGNORECASE),
    re.compile(r"disregard\s+(the\s+)?(above|previous)", re.IGNORECASE),
]


@dataclass
class SanitizationResult:
    """Result of input sanitization."""
    is_safe: bool
    cleaned_text: str
    warnings: list[str] = field(default_factory=list)
    injection_detected: bool = False


def sanitize_report_input(text: str) -> SanitizationResult:
    """Sanitize report text to prevent prompt injection.

    Returns cleaned text and warnings about suspicious content.
    Does NOT block the report — flags it and strips dangerous patterns.
    """
    warnings = []
    injection_detected = False

    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            injection_detected = True
            warnings.append(f"Suspicious pattern detected: {pattern.pattern}")

    # Strip null bytes
    cleaned = text.replace("\x00", "")

    # Strip control characters except newlines and tabs
    cleaned = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)

    return SanitizationResult(
        is_safe=not injection_detected,
        cleaned_text=cleaned,
        warnings=warnings,
        injection_detected=injection_detected,
    )


@dataclass
class RateLimitEntry:
    tokens: float
    last_refill: float


class RateLimiter:
    """Token bucket rate limiter.

    Each key gets `capacity` tokens, refilled at `refill_rate` per second.
    """

    def __init__(self, capacity: int = 60, refill_rate: float = 1.0):
        self.capacity = capacity
        self.refill_rate = refill_rate
        self._buckets: dict[str, RateLimitEntry] = {}

    def _refill(self, entry: RateLimitEntry, now: float) -> None:
        elapsed = now - entry.last_refill
        entry.tokens = min(self.capacity, entry.tokens + elapsed * self.refill_rate)
        entry.last_refill = now

    def allow(self, key: str, cost: int = 1) -> bool:
        """Check if a request is allowed and consume tokens."""
        now = time.monotonic()
        if key not in self._buckets:
            self._buckets[key] = RateLimitEntry(
                tokens=self.capacity, last_refill=now
            )

        entry = self._buckets[key]
        self._refill(entry, now)

        if entry.tokens >= cost:
            entry.tokens -= cost
            return True
        return False

    def remaining(self, key: str) -> int:
        """Get remaining tokens for a key."""
        now = time.monotonic()
        if key not in self._buckets:
            return self.capacity
        entry = self._buckets[key]
        self._refill(entry, now)
        return int(entry.tokens)

    def reset(self, key: Optional[str] = None) -> None:
        if key:
            self._buckets.pop(key, None)
        else:
            self._buckets.clear()


# Security headers for FastAPI middleware
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-XSS-Protection": "1; mode=block",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": "default-src 'self'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
