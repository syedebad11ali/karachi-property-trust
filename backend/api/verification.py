"""POST /verification/check — compare a claimed owner name with the registered one.

Returns only match / mismatch / unable_to_verify. Requires a logged-in user (session cookie + CSRF token).
"""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from backend.errors import ApiError
from backend.security.guards import current_session, login_required

bp = Blueprint("verification", __name__)


def _text(data: dict, key: str, max_len: int) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ApiError(f"'{key}' must be text.", 400, f"invalid_{key}")
    value = value.strip()
    if not value or len(value) > max_len:
        raise ApiError(f"'{key}' is required (max {max_len} characters).", 400, f"invalid_{key}")
    return value


@bp.post("/verification/check")
@login_required()
def check():
    kpt = current_app.extensions["kpt"]
    user_id, ip = str(current_session()["user_id"]), request.remote_addr or "unknown"   # remote_addr is the real client only behind TRUSTED_PROXY_HOPS proxies
    kpt.verify_limiter.check(f"user:{user_id}")
    kpt.verify_ip_limiter().check(f"ip:{ip}")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Request body must be a JSON object.", 400, "invalid_json")
    property_id = _text(data, "property_id", 40)
    kpt.verify_pair_limiter().check(f"{user_id}:{property_id.upper()}")   # guessing one property's owner name is capped per user
    return jsonify(kpt.verification_service().check(property_id, _text(data, "owner_name", 120), actor=ip))
