"""Admin two-factor (TOTP) management and step-up proofs. Thin blueprint: logic is in ``services/totp_service.py``.

* ``GET  /admin/totp/status``          none | pending | active, whether the server key is set, whether it is enforced
* ``POST /admin/totp/enroll/start``    password re-auth, returns the secret ONCE (manual key, otpauth URI and a QR code rendered locally by Segno, see ``services/totp_qr.py``)
* ``POST /admin/totp/enroll/confirm``  a correct code activates the secret and returns 10 one-time recovery codes ONCE (no-store)
* ``POST /admin/totp/disable``         password + a current code (or one recovery code)
* ``POST /admin/totp/stepup``          a current code (or one recovery code) => short-lived, one-time proof bound to this session and one action class
* ``POST /admin/totp/recovery/regenerate``  password + a current 6-digit code => a NEW set of recovery codes ONCE (no-store); the old set is dead
A recovery code (``recovery_code`` field) replaces ONLY the 6-digit code at the second-factor step. It never replaces the password, the session, CSRF
or the admin role, never turns two-factor off by itself, works once, and is counted by the same rate limiter as ordinary codes.
All routes need the ``admin`` role and CSRF (``/admin/`` is a protected prefix). Failed codes are rate limited and audited;
secrets, codes and proofs are never logged.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from backend.api.admin import _audit, _body, _kpt, _reauth
from backend.errors import ApiError
from backend.security.guards import current_session, role_required
from backend.services.totp_qr import provisioning_qr_data_uri
from backend.services.totp_service import ACTION_CLASSES

bp = Blueprint("admin_totp", __name__)
V1_ONLY = True


def _uid() -> str:
    return current_session()["user_id"]


def _code(data: dict) -> str:
    code = data.get("code")
    if not isinstance(code, str) or not 6 <= len(code) <= 10:
        raise ApiError("Enter the 6-digit code from your authenticator app.", 400, "invalid_code")
    return code


def _recovery_code(data: dict) -> str:
    code = data.get("recovery_code")
    if "code" in data or not isinstance(code, str) or not 8 <= len(code) <= 40:  # exactly one of the two fields
        raise ApiError("Enter either the 6-digit code or one recovery code.", 400, "invalid_code")
    return code


def _throttle() -> None:
    """Count every code attempt (success or not). Audits once when the limit trips."""
    limiter = _kpt().totp_limiter()
    try:
        limiter.check(f"user:{_uid()}")
        limiter.check(f"ip:{request.remote_addr or 'unknown'}")
    except ApiError:
        _audit("totp_rate_limited", _uid(), "too many two-factor attempts")
        raise


def _check_code(data: dict, *, enrolment: bool = False, allow_recovery: bool = False) -> None:
    _throttle()  # every attempt counts, whichever kind of code it is: switching kinds does not buy extra tries
    totp = _kpt().totp()
    if not enrolment and allow_recovery and "recovery_code" in data:
        if totp.consume_recovery_code(_uid(), _recovery_code(data)):
            _audit("totp_recovery_used", _uid(), f"remaining={totp.recovery_remaining(_uid())}")  # a count, never the code
            return
        _audit("totp_failed", _uid(), "recovery")  # never the submitted code; wrong, used, expired and other users' codes look the same
        raise ApiError("That recovery code is not valid.", 403, "invalid_code")
    ok = totp.confirm_enrolment(_uid(), _code(data)) if enrolment else totp.verify_active(_uid(), _code(data))
    if not ok:
        _audit("totp_failed", _uid(), "enrolment" if enrolment else "verification")  # never the submitted code
        raise ApiError("That code is not valid. Check the time on your device and try again.", 403, "invalid_code")


@bp.get("/admin/totp/status")
@role_required("admin")
def status():
    kpt = _kpt()
    state = kpt.totp().status(_uid())
    remaining = kpt.totp().recovery_remaining(_uid()) if state == "active" and kpt.totp().configured() else 0  # a count only
    return jsonify(status=state, configured=kpt.totp().configured(), required=kpt.settings.admin_totp_required, recovery_codes_remaining=remaining)


@bp.post("/admin/totp/enroll/start")
@role_required("admin")
def enroll_start():
    data = _body()
    _reauth(data)  # recent re-authentication
    sess = current_session()
    label = sess.get("email") or sess.get("username") or sess["name"]
    result = _kpt().totp().start_enrolment(_uid(), str(label))
    _audit("totp_enroll_started", _uid(), "")
    # the QR encodes the same URI, is rendered in-process and travels only in this no-store response (None if it cannot be rendered)
    resp = jsonify(**result, qr_svg_data_uri=provisioning_qr_data_uri(result["otpauth_uri"]))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.post("/admin/totp/enroll/confirm")
@role_required("admin")
def enroll_confirm():
    data = _body()
    _check_code(data, enrolment=True)
    _audit("totp_enabled", _uid(), "")
    codes = _kpt().totp().generate_recovery_codes(_uid())
    _audit("totp_recovery_generated", _uid(), f"count={len(codes)}")  # never the codes
    resp = jsonify(ok=True, status="active", recovery_codes=codes)  # the only time these are shown
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.post("/admin/totp/disable")
@role_required("admin")
def disable():
    data = _body()
    _reauth(data)
    if _kpt().totp().status(_uid()) == "active":
        _check_code(data, allow_recovery=True)  # the device OR a one-time recovery code, plus the password above; lost everything: docs/ADMIN.md
    _kpt().totp().disable(_uid())
    _audit("totp_disabled", _uid(), "")
    return jsonify(ok=True, status="none")


@bp.post("/admin/totp/stepup")
@role_required("admin")
def stepup():
    data = _body()
    action = data.get("action")
    if action not in ACTION_CLASSES:
        raise ApiError("Unknown action.", 400, "invalid_action")
    _check_code(data, allow_recovery=True)
    proof = _kpt().totp().issue_proof(_uid(), current_session()["id_hash"], action)
    _audit("totp_stepup_ok", _uid(), action)
    resp = jsonify(**proof)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.post("/admin/totp/recovery/regenerate")
@role_required("admin")
def recovery_regenerate():
    data = _body()
    _reauth(data)  # fresh password
    totp = _kpt().totp()
    if totp.status(_uid()) != "active":
        raise ApiError("Two-factor authentication must be on before recovery codes can be created.", 409, "totp_not_active")
    _check_code(data)  # AND a current 6-digit code from the device: a recovery code cannot mint more recovery codes
    codes = totp.generate_recovery_codes(_uid())
    _audit("totp_recovery_regenerated", _uid(), f"count={len(codes)}")  # never the codes
    resp = jsonify(ok=True, recovery_codes=codes)
    resp.headers["Cache-Control"] = "no-store"
    return resp
