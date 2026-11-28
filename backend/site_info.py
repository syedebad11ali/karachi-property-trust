"""Approved public contact and developer details for the information pages (About Us, Contact, footer).

Nothing here is invented or defaulted: every value comes from the environment (the owner sets it), is validated, and anything unset or
invalid is returned as ``None`` so the pages show "not configured" instead of a broken link. Only well-formed values leave this module:
emails are plain addresses (no display names, no control characters, no ``mailto:`` tricks), URLs must be ``https://`` with a host and
no embedded credentials, text fields are length-limited and stripped of control characters.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")

TEXT_LIMITS = {"contact_name": 120, "developer_name": 120, "developer_role": 120, "developer_bio": 600}
EMAIL_KEYS = ("contact_email", "support_email", "developer_email")
URL_KEYS = ("developer_profile_url", "github_url")
KEYS = ("contact_name", "contact_email", "support_email", "developer_name", "developer_role", "developer_bio", "developer_email",
        "developer_profile_url", "github_url")


def clean_text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = _CONTROL.sub(" ", value).strip()
    text = re.sub(r"\s+", " ", text)
    return text[:limit] if text else None


def clean_email(value) -> str | None:
    if not isinstance(value, str):
        return None
    email = value.strip()
    return email if len(email) <= 254 and _EMAIL.match(email) and ".." not in email else None


def clean_https_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url or len(url) > 300 or _CONTROL.search(url) or " " in url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or "." not in parts.hostname:
        return None
    return url


def public_site_info(settings) -> dict:
    """The only details the public API may return. ``configured`` is False until the owner supplies at least one contact route."""
    raw = {
        "contact_name": getattr(settings, "kpt_contact_name", None), "contact_email": getattr(settings, "contact_email", None),
        "support_email": getattr(settings, "kpt_support_email", None), "developer_name": getattr(settings, "kpt_developer_name", None),
        "developer_role": getattr(settings, "kpt_developer_role", None), "developer_bio": getattr(settings, "kpt_developer_bio", None),
        "developer_email": getattr(settings, "kpt_developer_email", None),
        "developer_profile_url": getattr(settings, "kpt_developer_profile_url", None), "github_url": getattr(settings, "kpt_github_url", None),
    }
    info: dict[str, str | None] = {}
    for key in KEYS:
        if key in TEXT_LIMITS:
            info[key] = clean_text(raw[key], TEXT_LIMITS[key])
        elif key in EMAIL_KEYS:
            info[key] = clean_email(raw[key])
        else:
            info[key] = clean_https_url(raw[key])
    contact_routes = [info[k] for k in ("contact_email", "support_email", "developer_email")]
    return {"contact": info, "configured": any(contact_routes)}
