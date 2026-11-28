"""GET /api/v1/site/info: the approved public contact and developer details (backend/site_info.py). Read-only, no account needed."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify

from backend.site_info import public_site_info

bp = Blueprint("site", __name__)
V1_ONLY = True


@bp.get("/site/info")
def site_info():
    return jsonify(public_site_info(current_app.extensions["kpt"].settings))   # Cache-Control: no-store is applied to every API response by the security headers
