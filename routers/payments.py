"""Razorpay Test Mode payment endpoints.

Endpoints:
- POST /payments/create/{order_id}  (authenticated)  Create/reuse Razorpay order
- POST /payments/verify             (authenticated)  Verify Checkout signature
- POST /payments/webhook            (no auth)        Razorpay webhook handler
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Header, Request, status

from sqlalchemy.orm import Session

from database import get_db
from oauth2 import get_current_user

from models import order

from services.payments import (
    create_razorpay_order,
    verify_payment,
    process_webhook_event,
    _verify_webhook_signature,
    RAZORPAY_MOCK_MODE,
)

router = APIRouter(
    prefix="/payments",
    tags=["Payments"]
)


@router.post("/create/{order_id}")
def create_payment_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user),
):
    """Create (or reuse) a Razorpay order for an internal ShopMind order.

    Returns only frontend-safe data: public key ID, Razorpay order ID,
    amount (paise), currency, and internal order ID.
    """
    result = create_razorpay_order(db, order_id, current_user)
    if result is None:
        # Distinguish not-found vs not-eligible vs not-owner by re-checking.
        order_obj = db.query(order).filter(order.id == order_id).first()
        if order_obj is None:
            raise HTTPException(status_code=404, detail="Order not found")
        if order_obj.user_id != current_user.id:
            raise HTTPException(status_code=403, detail="Not the order owner")
        raise HTTPException(
            status_code=400,
            detail="Order not eligible for payment initiation",
        )
    return result


@router.post("/verify")
def verify_payment_endpoint(
    razorpay_order_id: str | None = Header(None, alias="X-Razorpay-Order-Id"),
    razorpay_payment_id: str | None = Header(None, alias="X-Razorpay-Payment-Id"),
    razorpay_signature: str | None = Header(None, alias="X-Razorpay-Signature"),
    order_id: int = Header(..., alias="X-Internal-Order-Id"),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user),
):
    """Verify a Razorpay Checkout payment signature server-side.

    Accepts headers from the frontend callback:
    - X-Razorpay-Order-Id
    - X-Razorpay-Payment-Id
    - X-Razorpay-Signature
    - X-Internal-Order-Id

    In Razorpay mock mode, only X-Internal-Order-Id is required; the backend
    simulates the payment server-side using the database order amount.

    Verifies ownership, order ID match, HMAC signature, and server-side
    payment capture status before updating the internal order.
    """
    # In real Razorpay mode, all signature headers are required.
    if not RAZORPAY_MOCK_MODE:
        if not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
            raise HTTPException(
                status_code=400,
                detail="Missing Razorpay payment headers",
            )

    result = verify_payment(
        db,
        order_id,
        razorpay_order_id or "",
        razorpay_payment_id or "",
        razorpay_signature or "",
        current_user,
    )

    if not result.get("ok"):
        error = result.get("error", "verification_failed")
        if error == "order_not_found":
            raise HTTPException(status_code=404, detail="Order not found")
        if error == "not_owner":
            raise HTTPException(status_code=403, detail="Not the order owner")
        if error == "order_id_mismatch":
            raise HTTPException(
                status_code=400,
                detail="Razorpay order ID does not match the saved gateway order",
            )
        if error == "invalid_signature":
            raise HTTPException(status_code=400, detail="Invalid payment signature")
        if error == "payment_fetch_failed":
            raise HTTPException(
                status_code=502,
                detail="Could not verify payment with Razorpay",
            )
        if error == "amount_mismatch":
            raise HTTPException(
                status_code=400,
                detail="Payment amount does not match the order total",
            )
        raise HTTPException(status_code=400, detail=error)

    return {
        "ok": True,
        "order_id": order_id,
        "payment_status": result["payment_status"],
        "fulfilment_status": result["fulfilment_status"],
        "already_processed": result.get("already_processed", False),
        "note": result.get("note"),
    }


@router.post("/webhook")
async def razorpay_webhook(
    request: Request,
    db: Session = Depends(get_db),
):
    """Razorpay webhook endpoint (no authentication).

    Reads the raw HTTP request body, verifies the X-Razorpay-Signature
    using HMAC-SHA256 with RAZORPAY_WEBHOOK_SECRET, deduplicates events
    via the `events` table, and dispatches to the Stage 3 payment/reservation
    services.

    Handles:
    - order.paid / payment.captured → confirm payment
    - payment.failed → fail payment

    Always returns 200 to acknowledge receipt (Razorpay retries on non-2xx).
    """
    # Read the raw body for signature verification (must not be parsed first).
    body = await request.body()

    signature = request.headers.get("X-Razorpay-Signature", "")
    event_id = request.headers.get("X-Razorpay-Event-Id", "")

    # Verify webhook signature before processing the payload.
    if not signature or not _verify_webhook_signature(body, signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )

    if not event_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-Razorpay-Event-Id header",
        )

    # Parse the payload after signature verification.
    try:
        payload = json.loads(body)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload",
        )

    event_type = payload.get("event", "")

    # Only process events we care about; acknowledge everything else.
    if event_type not in (
        "order.paid",
        "payment.captured",
        "payment.failed",
    ):
        return {"ok": True, "ignored": True, "event_type": event_type}

    result = process_webhook_event(db, event_id, event_type, payload)
    return result
