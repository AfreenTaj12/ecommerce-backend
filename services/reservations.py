"""Stock reservation and order lifecycle service.

Design invariants:
- Products.stock is AVAILABLE stock. At checkout it is decremented and an
  active StockReservation holds that quantity until payment is confirmed or
  the reservation expires/is released.
- Stock is restored exactly once per reservation, only while the reservation
  is still "active" and the order is not Paid, under row locks.
- Lock order is always: order -> reservations (by product_id) -> products
  (ascending). This matches checkout's ascending product locking and avoids
  deadlocks between release/expiry/confirm paths.
- Paid orders never go through the unpaid release path (no stock restore).
"""

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from models import order, Products, StockReservation

RESERVATION_EXPIRY_MINUTES = int(os.getenv("STOCK_RESERVATION_EXPIRY_MINUTES", "15"))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_reservation(db, order_id: int, product_id: int, quantity: int) -> StockReservation:
    """Create an active reservation holding ``quantity`` of ``product_id``
    for ``order_id``. Caller must hold the product lock and have already
    decremented Products.stock."""
    res = StockReservation(
        order_id=order_id,
        product_id=product_id,
        reserved_quantity=quantity,
        status="active",
        expires_at=_utcnow() + timedelta(minutes=RESERVATION_EXPIRY_MINUTES),
    )
    db.add(res)
    return res


def _lock_order(db, order_id: int):
    return db.query(order).filter(order.id == order_id).with_for_update().first()


def _restore_reservation(db, res: StockReservation, order_obj, new_status: str) -> bool:
    """Restore stock for ``res`` exactly once if it is still active and the
    order is not Paid. Caller holds the order and reservation locks.
    Returns True if stock was restored."""
    if res.status != "active":
        return False
    if order_obj.payment_status == "Paid":
        # Paid orders must not use the unpaid release path.
        res.status = "confirmed"
        res.updated_at = _utcnow()
        return False

    product = (
        db.query(Products)
        .filter(Products.id == res.product_id)
        .with_for_update()
        .first()
    )
    if product is not None:
        product.stock += res.reserved_quantity

    res.status = new_status
    res.updated_at = _utcnow()
    return True


def release_expired_reservations_for_products(db, product_ids: list[int]) -> int:
    """Restore stock for active, expired reservations only for the given
    products. Orders are not cancelled here (handled by the admin expiry
    sweep). Active reservations always belong to unpaid orders, so no payment
    check is needed. Does NOT commit; caller commits. Locks reservations then
    products, ascending by product_id, matching the documented lock order."""
    released = 0
    for product_id in sorted(set(product_ids)):
        reservations = (
            db.query(StockReservation)
            .filter(
                StockReservation.product_id == product_id,
                StockReservation.status == "active",
                StockReservation.expires_at < func.now(),
            )
            .order_by(StockReservation.id)
            .with_for_update()
            .all()
        )
        product = None
        for res in reservations:
            if product is None:
                product = (
                    db.query(Products)
                    .filter(Products.id == product_id)
                    .with_for_update()
                    .first()
                )
                if product is None:
                    break
            product.stock += res.reserved_quantity
            res.status = "expired"
            res.updated_at = _utcnow()
            released += 1
    return released


def release_reservations_for_order(db, order_id: int, new_status: str = "released") -> int:
    """Release active reservations for an order, restoring stock exactly once.
    No-ops (returns 0) if the order is Paid. Does NOT commit; caller commits."""
    order_obj = _lock_order(db, order_id)
    if order_obj is None:
        return 0
    if order_obj.payment_status == "Paid":
        return 0

    reservations = (
        db.query(StockReservation)
        .filter(
            StockReservation.order_id == order_id,
            StockReservation.status == "active",
        )
        .order_by(StockReservation.product_id)
        .with_for_update()
        .all()
    )
    restored = 0
    for res in reservations:
        if _restore_reservation(db, res, order_obj, new_status):
            restored += 1
    return restored


def confirm_payment(db, order_id: int):
    """Simulate successful payment: mark payment Paid, confirm active
    reservations (no stock restore), move order to Confirmed if Payment
    Pending. Idempotent. Does NOT commit; caller commits."""
    order_obj = _lock_order(db, order_id)
    if order_obj is None:
        return None
    if order_obj.payment_status == "Paid":
        return order_obj

    order_obj.payment_status = "Paid"
    reservations = (
        db.query(StockReservation)
        .filter(
            StockReservation.order_id == order_id,
            StockReservation.status == "active",
        )
        .order_by(StockReservation.product_id)
        .with_for_update()
        .all()
    )
    for res in reservations:
        res.status = "confirmed"
        res.updated_at = _utcnow()

    if order_obj.status == "Payment Pending":
        order_obj.status = "Confirmed"
    return order_obj


def fail_payment(db, order_id: int):
    """Simulate payment failure: mark payment Failed, release active
    reservations (restore stock), cancel the order. Idempotent. Does NOT
    commit; caller commits."""
    order_obj = _lock_order(db, order_id)
    if order_obj is None:
        return None
    if order_obj.payment_status == "Paid":
        # Already paid; do not release.
        return order_obj

    order_obj.payment_status = "Failed"
    reservations = (
        db.query(StockReservation)
        .filter(
            StockReservation.order_id == order_id,
            StockReservation.status == "active",
        )
        .order_by(StockReservation.product_id)
        .with_for_update()
        .all()
    )
    for res in reservations:
        _restore_reservation(db, res, order_obj, "released")
    order_obj.status = "Cancelled"
    return order_obj


def process_expired_reservations(db) -> int:
    """Release active reservations past their expiry, restoring stock and
    cancelling unpaid orders. Returns the number processed. Safe to call
    repeatedly and concurrently; only active expired reservations are
    processed and stock is restored once under lock."""
    released = 0
    while True:
        candidate = (
            db.query(StockReservation.id, StockReservation.order_id)
            .filter(
                StockReservation.status == "active",
                StockReservation.expires_at < func.now(),
            )
            .order_by(StockReservation.product_id)
            .first()
        )
        if candidate is None:
            break

        order_obj = _lock_order(db, candidate.order_id)
        if order_obj is None:
            res = (
                db.query(StockReservation)
                .filter(StockReservation.id == candidate.id)
                .with_for_update()
                .first()
            )
            if res is not None and res.status == "active":
                res.status = "expired"
                res.updated_at = _utcnow()
                db.commit()
                released += 1
            continue

        res = (
            db.query(StockReservation)
            .filter(StockReservation.id == candidate.id)
            .with_for_update()
            .first()
        )
        if res is None or res.status != "active":
            db.commit()
            continue

        if order_obj.payment_status == "Paid":
            # Paid: do not restore stock via expiry; confirm instead.
            res.status = "confirmed"
            res.updated_at = _utcnow()
            db.commit()
            released += 1
            continue

        if _restore_reservation(db, res, order_obj, "expired"):
            released += 1
        if order_obj.status == "Payment Pending" and order_obj.payment_status != "Paid":
            order_obj.status = "Cancelled"
        db.commit()

    return released
