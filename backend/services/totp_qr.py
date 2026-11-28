"""Local, server-side QR code for admin TOTP enrolment (Segno).

The QR encodes the EXISTING provisioning URI built by PyOTP (``TotpService.start_enrolment``). It is rendered here, in-process:
the secret and the URI are never sent to a QR web service. The result is a self-contained ``data:image/svg+xml`` URI that the page
shows through an ``<img>`` (an image cannot run script, and the CSP already allows ``img-src data:``). Nothing here logs, stores or
caches anything: the caller returns it only in the ``no-store`` enrolment response to the administrator who started enrolment.

Fail-soft by design: if the QR cannot be produced the enrolment still works through the manual setup key (``None`` is returned and
only the exception CLASS is logged, never the URI or the secret).
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_PREFIX = "otpauth://totp/"


def provisioning_qr_data_uri(otpauth_uri: str) -> str | None:
    """A standard (never Micro) QR code, error correction M, 6 px modules, 4-module quiet zone, opaque white background, as an SVG data URI."""
    if not isinstance(otpauth_uri, str) or not otpauth_uri.startswith(_PREFIX):
        return None
    try:
        import segno  # pinned in pyproject.toml; imported lazily so a missing package degrades to the manual key
        qr = segno.make_qr(otpauth_uri, error="m", boost_error=False)
        # dark/light are explicit: the default background is transparent, which phones cannot scan on a dark page
        return qr.svg_data_uri(scale=6, border=4, dark="#000000", light="#ffffff", svgclass=None, lineclass=None)
    except Exception as exc:  # noqa: BLE001 - never include the URI/secret in the message
        log.warning("TOTP QR code could not be rendered (%s); the manual setup key is still available.", type(exc).__name__)
        return None
