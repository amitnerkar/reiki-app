from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict

import razorpay
import requests


@dataclass(frozen=True)
class RazorpayConfig:
    key_id: str
    key_secret: str
    currency: str


@dataclass(frozen=True)
class RazorpayXConfig:
    key_id: str
    key_secret: str


def _money_to_paise(amount_inr: Decimal) -> int:
    q = amount_inr.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(q * 100)


def razorpay_client(cfg: RazorpayConfig) -> razorpay.Client:
    c = razorpay.Client(auth=(cfg.key_id, cfg.key_secret))
    return c


def create_order(amount_inr: Decimal, receipt: str, cfg: RazorpayConfig) -> Dict[str, Any]:
    client = razorpay_client(cfg)
    data = {
        "amount": _money_to_paise(amount_inr),
        "currency": cfg.currency,
        "receipt": receipt,
        "payment_capture": 1,
    }
    return client.order.create(data=data)


def verify_signature(order_id: str, payment_id: str, signature: str, cfg: RazorpayConfig) -> bool:
    client = razorpay_client(cfg)
    try:
        client.utility.verify_payment_signature(
            {"razorpay_order_id": order_id, "razorpay_payment_id": payment_id, "razorpay_signature": signature}
        )
        return True
    except razorpay.errors.SignatureVerificationError:
        return False


def create_master_payout(
    *,
    amount_inr: Decimal,
    fund_account_id: str,
    booking_id: int,
    cfg: RazorpayXConfig,
) -> Dict[str, Any]:
    """
    RazorpayX Payout creation (network call). Intended to run in background worker.
    """
    url = "https://api.razorpay.com/v1/payouts"
    auth = (cfg.key_id, cfg.key_secret)

    payload = {
        "account_number": os.getenv("RAZORPAYX_ACCOUNT_NUMBER", ""),  # set in env if required by your setup
        "fund_account_id": fund_account_id,
        "amount": int((amount_inr.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) * 100),
        "currency": "INR",
        "mode": "IMPS",
        "purpose": "payout",
        "queue_if_low_balance": True,
        # Idempotency-ish marker: unique reference id per booking
        "reference_id": f"booking-{booking_id}",
        "narration": f"Reiki booking #{booking_id}",
    }

    r = requests.post(url, json=payload, auth=auth, timeout=20)
    r.raise_for_status()
    return r.json()