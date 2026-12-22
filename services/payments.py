"""Razorpay Test Mode payment service layer.

Design invariants:
- Razorpay credentials and webhook secret are backend-only; only the public
  key ID is exposed to the frontend.
- Prices in the internal database are stored in INR (e.g. 1000 = ₹1000).
  Razorpay expects amounts in paise (₹1000 = 100000 paise), so conversion
  multiplies by 100. Never trust a client-supplied amount.
- orders.payment_id stores the Razorpay order ID (gateway order reference).
- No database transaction is held open during the external Razorpay API call.
- Signature verification uses HMAC-SHA256 with constant-time comparison.
- Webhook events are deduplicated via the existing `events` table
  (event_id unique constraint). Already-processed events are acknowledged
  without repeating business effects.
- A paid order is never downgraded by a later failure event.
- Late payment after reservation expiry is flagged for review, not fulfilled.
"""

import hmac
import hashlib
import os
import json
import logging

import requests
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import order, StockReservation
from services.reservations import confirm_payment, fail_payment

load_dotenv()

logger = logging.getLogger(__name__)

RAZORPAY_MODE = os.getenv("RAZORPAY_MODE", "test")
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
RAZORPAY_MOCK_MODE = os.getenv("RAZORPAY_MOCK_MODE", "false").lower() == "true"

# Production protection: mock mode must never operate in production.
APP_ENV = os.getenv("APP_ENV", "development")
if APP_ENV == "production":
    RAZORPAY_MOCK_MODE = False

# Mock data returned when RAZORPAY_MOCK_MODE=true (test environment only).
MOCK_RAZORPAY_ORDER_ID = "rzp_test_mock_order_id"
MOCK_RAZORPAY_PAYMENT_ID = "rzp_test_mock_payment_id"

CURRENCY = "INR"

# Paise per INR unit. Internal prices are in INR; Razorpay expects paise.
PAISE_PER_INR = 100

# Order statuses eligible for payment initiation.
ELIGIBLE_FULFILMENT_STATUSES = {"Payment Pending"}
ELIGIBLE_PAYMENT_STATUSES = {"Pending"}

# Razorpay event types we handle.
WEBHOOK_EVENT_PAID = "order.paid"
WEBHOOK_EVENT_CAPTURED = "payment.captured"
WEBHOOK_EVENT_FAILED = "payment.failed"


RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


def _razorpay_request(method: str, path: str, payload: dict = None) -> dict:
    """Make an authenticated request to the Razorpay API (Test Mode).

    Uses HTTP Basic Auth with (key_id, key_secret). No SDK dependency.
    """
    url = f"{RAZORPAY_API_BASE}{path}"
    auth = HTTPBasicAuth(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET)
    if method.upper() == "POST":
        resp = requests.post(url, json=payload, auth=auth, timeout=15)
    elif method.upper() == "GET":
        resp = requests.get(url, auth=auth, timeout=15)
    else:
        raise ValueError(f"Unsupported Razorpay method: {method}")

    if resp.status_code >= 400:
        raise RuntimeError(
            f"Razorpay API error {resp.status_code}: {resp.text}"
        )
    return resp.json()


def create_razorpay_order_on_gateway(amount_paise: int, receipt: str, notes: dict) -> str:
    """Create a Razorpay order and return its ID.

    In RAZORPAY_MOCK_MODE, returns a mock order ID without calling the API.
    """
    if RAZORPAY_MOCK_MODE:
        return MOCK_RAZORPAY_ORDER_ID
    data = _razorpay_request(
        "POST",
        "/orders",
        {
            "amount": amount_paise,
            "currency": CURRENCY,
            "receipt": receipt,
            "notes": notes,
        },
    )
    return data["id"]


def fetch_razorpay_payment(payment_id: str) -> dict:
    """Fetch a Razorpay payment's details from the gateway.

    In RAZORPAY_MOCK_MODE, returns mock captured payment data.
    """
    if RAZORPAY_MOCK_MODE:
        return {
            "id": payment_id,
            "status": "captured",
            "amount": 200000,
            "order_id": MOCK_RAZORPAY_ORDER_ID,
        }
    return _razorpay_request("GET", f"/payments/{payment_id}")


def inr_to_paise(amount_inr: int) -> int:
    """Convert an INR amount to paise for Razorpay."""
    return int(amount_inr) * PAISE_PER_INR


def _verify_razorpay_signature(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    """Verify Razorpay Checkout payment signature using HMAC-SHA256.

    The signed payload is `razorpay_order_id|razorpay_payment_id`.
    Comparison uses hmac.compare_digest for constant-time safety.
    """
    if not RAZORPAY_KEY_SECRET:
        return False

    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(
        RAZORPAY_KEY_SECRET.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature or "")


def _verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    """Verify Razorpay webhook signature using HMAC-SHA256 on the raw body."""
    if not RAZORPAY_WEBHOOK_SECRET:
        return False
    expected = hmac.new(
        RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def create_razorpay_order(db: Session, order_id: int, current_user) -> dict:
    """Create (or reuse) a Razorpay order for an internal ShopMind order.

    Does NOT hold a DB transaction open during the external Razorpay API call.
    Returns a dict with only frontend-safe data: key_id, razorpay_order_id,
    amount (paise), currency, and internal order_id.
    """
    # Lock the order row briefly to check eligibility and existing payment_id.
    order_obj = (
        db.query(order)
        .filter(order.id == order_id)
        .with_for_update()
        .first()
    )
    if order_obj is None:
        db.commit()
        return None

    # Ownership check.
    if order_obj.user_id != current_user.id:
        db.commit()
        return None

    # Eligibility: fulfilment must be Payment Pending and payment must be Pending.
    if order_obj.status not in ELIGIBLE_FULFILMENT_STATUSES:
        db.commit()
        return None
    if order_obj.payment_status not in ELIGIBLE_PAYMENT_STATUSES:
        db.commit()
        return None

    # Verify the order still has an active, non-expired stock reservation.
    active_reservation = (
        db.query(StockReservation)
        .filter(
            StockReservation.order_id == order_id,
            StockReservation.status == "active",
            StockReservation.expires_at >= func.now(),
        )
        .first()
    )
    if active_reservation is None:
        db.commit()
        return None

    # Reuse existing Razorpay order if one was already created.
    if order_obj.payment_id:
        existing_razorpay_order_id = order_obj.payment_id
        db.commit()
        return {
            "key_id": RAZORPAY_KEY_ID,
            "razorpay_order_id": existing_razorpay_order_id,
            "amount": inr_to_paise(order_obj.total_price),
            "currency": CURRENCY,
            "order_id": order_obj.id,
            "is_mock": RAZORPAY_MOCK_MODE,
        }

    # Release the lock before the slow external API call.
    db.commit()

    # Create Razorpay order externally (no DB transaction open).
    razorpay_order_id = create_razorpay_order_on_gateway(
        amount_paise=inr_to_paise(order_obj.total_price),
        receipt=f"shopmind_order_{order_id}",
        notes={"internal_order_id": str(order_id)},
    )

    # Save the Razorpay order ID against the internal order.
    order_obj = (
        db.query(order)
        .filter(order.id == order_id)
        .with_for_update()
        .first()
    )
    if order_obj is None:
        db.commit()
        return None
    if order_obj.user_id != current_user.id:
        db.commit()
        return None
    # Only set if not already set (another request may have won the race).
    if not order_obj.payment_id:
        order_obj.payment_id = razorpay_order_id
        db.commit()
    else:
        # Another request set it first; reuse theirs and commit to release lock.
        db.commit()

    return {
        "key_id": RAZORPAY_KEY_ID,
        "razorpay_order_id": order_obj.payment_id,
        "amount": inr_to_paise(order_obj.total_price),
        "currency": CURRENCY,
        "order_id": order_obj.id,
        "is_mock": RAZORPAY_MOCK_MODE,
    }


def verify_payment(
    db: Session,
    order_id: int,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
    current_user,
) -> dict:
    """Verify a Razorpay Checkout payment and update the internal order.

    Steps:
    1. Find the order and verify ownership.
    2. Verify the Razorpay order ID matches the saved gateway order ID.
    3. Verify the HMAC-SHA256 signature (constant-time).
    4. Fetch the payment from Razorpay server-side to confirm captured status.
    5. On success: confirm payment + reservations (Stage 3 service).
    6. On failure: fail payment + release reservations (Stage 3 service).
    7. Late payment after expiry: flag for review, do not downgrade paid orders.

    Idempotent: safe to call repeatedly.
    """
    order_obj = (
        db.query(order)
        .filter(order.id == order_id)
        .with_for_update()
        .first()
    )
    if order_obj is None:
        db.commit()
        return {"ok": False, "error": "order_not_found"}

    if order_obj.user_id != current_user.id:
        db.commit()
        return {"ok": False, "error": "not_owner"}

    # Mock-mode backend-controlled payment simulation (local development only).
    # Triggered only when the client does NOT send Razorpay signature headers.
    # No Razorpay API call, no client signature, amount from database order.
    if RAZORPAY_MOCK_MODE and not razorpay_signature:
        # Defense in depth: never process mock payments in production.
        if APP_ENV == "production":
            db.commit()
            return {
                "ok": False,
                "error": "mock_payment_disabled_in_production",
            }

        already_paid = order_obj.payment_status == "Paid"

        if already_paid:
            # Idempotent no-op: return existing paid state without side effects.
            db.commit()
            return {
                "ok": True,
                "payment_status": "Paid",
                "fulfilment_status": order_obj.status,
                "already_processed": True,
                "note": "mock_payment_already_paid",
            }

        # Simulate successful payment capture using the actual DB order amount.
        confirm_payment(db, order_id)
        db.commit()
        return {
            "ok": True,
            "payment_status": "Paid",
            "fulfilment_status": order_obj.status,
            "already_processed": False,
            "note": "mock_payment_simulated",
        }

    # The Razorpay order ID must match the gateway order saved for this order.
    if order_obj.payment_id != razorpay_order_id:
        db.commit()
        return {"ok": False, "error": "order_id_mismatch"}

    # Verify signature (constant-time).
    if not _verify_razorpay_signature(
        razorpay_order_id, razorpay_payment_id, razorpay_signature
    ):
        db.commit()
        return {"ok": False, "error": "invalid_signature"}

    # Fetch payment status server-side from Razorpay before trusting the
    # client callback. Never trust client-provided amount or status.
    try:
        payment = fetch_razorpay_payment(razorpay_payment_id)
    except Exception:
        db.commit()
        return {"ok": False, "error": "payment_fetch_failed"}

    payment_status = payment.get("status")
    payment_amount = payment.get("amount")  # in paise

    # Verify the captured amount matches the internal order total (in paise).
    expected_amount = inr_to_paise(order_obj.total_price)
    if payment_amount is not None and int(payment_amount) != expected_amount:
        db.commit()
        return {"ok": False, "error": "amount_mismatch"}

    already_paid = order_obj.payment_status == "Paid"

    if payment_status == "captured":
        if already_paid:
            # Already processed; idempotent no-op.
            db.commit()
            return {
                "ok": True,
                "payment_status": "Paid",
                "fulfilment_status": order_obj.status,
                "already_processed": True,
            }

        # Confirm payment and reservations via Stage 3 service (no stock restore).
        confirm_payment(db, order_id)
        db.commit()
        return {
            "ok": True,
            "payment_status": "Paid",
            "fulfilment_status": order_obj.status,
            "already_processed": False,
        }

    if payment_status in ("failed", "refunded"):
        if already_paid:
            # Never downgrade an already-paid order.
            db.commit()
            return {
                "ok": True,
                "payment_status": "Paid",
                "fulfilment_status": order_obj.status,
                "already_processed": True,
                "note": "failure_event_after_payment_success_ignored",
            }

        fail_payment(db, order_id)
        db.commit()
        return {
            "ok": True,
            "payment_status": "Failed",
            "fulfilment_status": order_obj.status,
            "already_processed": False,
        }

    # Unknown/pending payment status: leave as-is for review.
    db.commit()
    return {
        "ok": False,
        "error": f"unexpected_payment_status:{payment_status}",
    }


def process_webhook_event(
    db: Session,
    event_id: str,
    event_type: str,
    payload: dict,
) -> dict:
    """Process a Razorpay webhook event with duplicate detection.

    Uses the existing `events` table (event_id unique constraint) for
    idempotency. Already-processed events are acknowledged without
    repeating business effects.

    Handles:
    - order.paid / payment.captured → confirm payment
    - payment.failed → fail payment

    Edge case: a failure event arriving after payment success does not
    downgrade the order. Late payment after reservation expiry is flagged
    for review.
    """
    from models import Event

    # Duplicate detection: check if this event was already processed.
    existing = (
        db.query(Event)
        .filter(Event.event_id == event_id)
        .with_for_update()
        .first()
    )
    if existing is not None:
        db.commit()
        return {
            "ok": True,
            "already_processed": True,
            "event_id": event_id,
        }

    # Record the event as processed (claim it) before doing business logic.
    # If two simultaneous deliveries race, only one wins the insert.
    new_event = Event(
        event_id=event_id,
        event_type=event_type,
        payload=payload,
        status="processing",
    )
    db.add(new_event)
    try:
        db.flush()
    except Exception:
        # Another request inserted the same event_id first (unique constraint).
        db.rollback()
        existing = (
            db.query(Event)
            .filter(Event.event_id == event_id)
            .first()
        )
        if existing is not None:
            db.commit()
            return {
                "ok": True,
                "already_processed": True,
                "event_id": event_id,
            }
        db.commit()
        return {"ok": False, "error": "event_record_failed"}

    # Extract order/payment identifiers from the payload.
    razorpay_order_id = None
    razorpay_payment_id = None

    if event_type in (WEBHOOK_EVENT_PAID, WEBHOOK_EVENT_CAPTURED):
        entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
        razorpay_order_id = entity.get("order_id")
        razorpay_payment_id = entity.get("id")
    elif event_type == WEBHOOK_EVENT_FAILED:
        entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
        razorpay_order_id = entity.get("order_id")
        razorpay_payment_id = entity.get("id")

    result = {"ok": True, "already_processed": False, "event_id": event_id}

    if razorpay_order_id:
        # Find the internal order by Razorpay order ID (saved in payment_id).
        order_obj = (
            db.query(order)
            .filter(order.payment_id == razorpay_order_id)
            .with_for_update()
            .first()
        )

        if order_obj is not None:
            already_paid = order_obj.payment_status == "Paid"

            if event_type in (WEBHOOK_EVENT_PAID, WEBHOOK_EVENT_CAPTURED):
                if not already_paid:
                    confirm_payment(db, order_obj.id)
                # If already paid, do nothing (no downgrade).
            elif event_type == WEBHOOK_EVENT_FAILED:
                if already_paid:
                    # Never downgrade an already-paid order.
                    pass
                else:
                    fail_payment(db, order_obj.id)

    # Mark the event as processed.
    new_event.status = "processed"
    db.commit()

    return result
