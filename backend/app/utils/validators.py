"""Validation helpers for job domains, URLs and watch intervals."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
_SENSITIVE_PARAM_RE = re.compile(
    r"([?&](?:api_key|apikey|key|token|access_token|secret|client_secret|password|signature|x-api-key)=)[^&\s'\"<>]+",
    re.IGNORECASE,
)

# Verified Indian government recruitment / exam portals used for job watches.
OFFICIAL_JOB_DOMAINS: tuple[str, ...] = (
    "ssc.gov.in",
    "ssc.nic.in",
    "ibps.in",
    "rrbcdg.gov.in",
    "rrbapply.gov.in",
    "indianrailways.gov.in",
    "upsc.gov.in",
    "upsconline.nic.in",
    "bank.sbi",
    "sbi.co.in",
    "rbi.org.in",
    "opportunities.rbi.org.in",
    "isro.gov.in",
    "drdo.gov.in",
    "aiims.edu",
    "nta.ac.in",
    "ntaexam.nic.in",
)

MIN_CHECK_INTERVAL_MINUTES = 15
MAX_CHECK_INTERVAL_MINUTES = 24 * 60


def domain_from_url(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def is_official_domain(url_or_domain: str, allowed: list[str] | tuple[str, ...] | None = None) -> bool:
    """True when the host equals or is a subdomain of an allowed official domain."""

    host = url_or_domain.lower().removeprefix("www.")
    if "://" in host:
        host = domain_from_url(host)
    domains = list(allowed) if allowed else list(OFFICIAL_JOB_DOMAINS)
    for domain in domains:
        normalized = domain.lower().removeprefix("www.").strip()
        if host == normalized or host.endswith(f".{normalized}"):
            return True
    return False


def is_https_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def clamp_interval(minutes: int) -> int:
    return max(MIN_CHECK_INTERVAL_MINUTES, min(MAX_CHECK_INTERVAL_MINUTES, minutes))


def sanitize_url(url: str) -> str:
    """Strip query parameters and fragments from provider URLs before exposing them."""

    if not url:
        return ""
    try:
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"} and parsed.hostname:
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/") if not parsed.path or parsed.path == "/" else f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    except ValueError:
        pass
    return _SENSITIVE_PARAM_RE.sub(r"\1[REDACTED]", url)


def redact_text_urls(text: str) -> str:
    """Redact full URL query strings in client-facing error messages."""

    if not text:
        return ""
    redacted = _URL_RE.sub(lambda m: sanitize_url(m.group(0)), text)
    return _SENSITIVE_PARAM_RE.sub(r"\1[REDACTED]", redacted)
