from __future__ import annotations

import os
from decimal import Decimal
from flask import Blueprint, current_app, request, abort, jsonify

from . import db
from .models import Booking
from .payments import RazorpayXConfig, create_master_payout

bp = Blueprint("tasks", __name__, url_prefix="/tasks")


@bp.post("/payout")
def run_payout():
    """
    Cloud Tasks calls this endpoint.
    Protect it with a shared secret header and keep it unauthenticated from the public internet
    via Cloud Run ingress settings if you can.
    """
    secret = request.headers.get("X-Tasks-Secret", "")
    if not secret or secret != current_app.config.get("TASKS_SHARED_SECRET"):
        abort(403)

    data = request.get_json(silent=True) or {}
    booking_id = int(data.get("booking_id", 0))
    if booking_id <= 0:
        abort(400, "Missing booking_id")

    b = db.session.get(Booking, booking_id)
    if not b:
        abort(404)

    # Idempotency: if already succeeded, acknowledge.
    if b.payout_status == "succeeded":
        return jsonify({"ok": True, "status": "already_succeeded"})

    if b.status != "paid":
        b.payout_status = "skipped_not_paid"
        db.session.commit()
        return jsonify({"ok": True, "status": "skipped_not_paid"})

    # TODO: replace with your real provider fund_account_id storage
    fund_account_id = os.getenv("DEMO_PROVIDER_FUND_ACCOUNT_ID", "")
    if not fund_account_id:
        b.payout_status = "failed"
        b.payout_last_error = "Missing provider fund_account_id"
        b.payout_attempts += 1
        db.session.commit()
        abort(500, "Missing provider fund_account_id")

    # Commission split (example)
    commission_pct = Decimal(str(current_app.config["COMMISSION_PCT"]))
    provider_amount = (Decimal(b.amount_inr) * (Decimal("1.00") - commission_pct)).quantize(Decimal("0.01"))

    cfgx = RazorpayXConfig(
        key_id=os.getenv("RAZORPAYX_KEY_ID", ""),
        key_secret=os.getenv("RAZORPAYX_KEY_SECRET", ""),
    )
    if not cfgx.key_id or not cfgx.key_secret:
        b.payout_status = "failed"
        b.payout_last_error = "Missing RazorpayX credentials"
        b.payout_attempts += 1
        db.session.commit()
        abort(500, "Missing RazorpayX env vars")

    try:
        resp = create_master_payout(
            amount_inr=provider_amount,
            fund_account_id=fund_account_id,
            booking_id=b.id,
            cfg=cfgx,
        )
        b.payout_status = "succeeded"
        b.payout_provider_ref = resp.get("id")
        b.payout_last_error = None
        db.session.commit()
        return jsonify({"ok": True, "status": "succeeded", "payout_id": b.payout_provider_ref})
    except Exception as e:
        # Let Cloud Tasks retry by returning 5xx.
        b.payout_status = "failed"
        b.payout_last_error = str(e)[:2000]
        b.payout_attempts += 1
        db.session.commit()
        abort(500, "Payout failed")