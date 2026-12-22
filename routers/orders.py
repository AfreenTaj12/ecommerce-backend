from fastapi import APIRouter, Depends, HTTPException, Header

import hashlib
import json

from sqlalchemy.exc import IntegrityError

from sqlalchemy.orm import Session

from database import get_db

from oauth2 import get_current_user,get_current_admin

from models import order, Products, OrderItem, User, StockReservation

from schemas import OrderCreate,OrderStatusUpdate, OrderOut, OrderItemOut, AdminOrderOut

from services.reservations import (
    create_reservation,
    release_expired_reservations_for_products,
    release_reservations_for_order,
    confirm_payment,
    fail_payment,
    process_expired_reservations,
)


router = APIRouter(
    prefix="/orders",
    tags=["Orders"]
)


def _compute_request_hash(items):
    """Stable hash of the checkout contents so the same Idempotency-Key can
    be compared against a previous request with different items."""
    canonical = json.dumps(
        sorted([[item.product_id, item.quantity] for item in items]),
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


@router.post("/")
def create_order(
    order_data: OrderCreate,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    total_price = 0
    locked_products = []

    request_hash = _compute_request_hash(order_data.items) if idempotency_key else None

    try:
        # Release expired reservations only for the products in this cart so
        # their stock is available for checkout. Targeted (not a full sweep)
        # to keep checkout fast; order cleanup is handled by the admin expiry
        # sweep. Does not commit; create_order commits atomically below.
        release_expired_reservations_for_products(
            db, [item.product_id for item in order_data.items]
        )

        # Fast path: a previous request with this key already created an order.
        if idempotency_key:
            existing = db.query(order).filter(
                order.user_id == current_user.id,
                order.idempotency_key == idempotency_key
            ).first()
            if existing:
                if existing.request_hash != request_hash:
                    raise HTTPException(
                        status_code=409,
                        detail="Idempotency-Key reused with different checkout items"
                    )
                return existing

        # Sort items by product_id so all transactions acquire row locks
        # in a consistent order. This prevents deadlocks when two concurrent
        # orders contain overlapping products in different sequences.
        sorted_items = sorted(order_data.items, key=lambda i: i.product_id)

        # Lock and validate every product row before changing anything.
        # with_for_update() issues SELECT ... FOR UPDATE so PostgreSQL
        # blocks other transactions from touching these rows until we commit.
        for item in sorted_items:

            product = db.query(Products).filter(
                Products.id == item.product_id
            ).with_for_update().first()

            # Check if product exists
            if not product:
                raise HTTPException(
                    status_code=404,
                    detail=f"Product {item.product_id} not found"
                )

            # Check available stock while the row is locked.
            if product.stock < item.quantity:
                raise HTTPException(
                    status_code=400,
                    detail=f"Not enough stock for {product.name}"
                )

            # Calculate price for this item
            item_total = product.price * item.quantity

            # Add to total order price
            total_price += item_total

            locked_products.append((product, item))

        # Create the main order with payment Pending and fulfilment
        # Payment Pending. Idempotency key and request hash are stored.
        new_order = order(
            user_id=current_user.id,
            total_price=total_price,
            status="Payment Pending",
            payment_status="Pending",
            idempotency_key=idempotency_key,
            request_hash=request_hash
        )

        db.add(new_order)

        # Get the generated order ID without committing yet.
        # The UNIQUE(user_id, idempotency_key) constraint is enforced here, so
        # a concurrent duplicate request raises IntegrityError instead of
        # deducting stock twice.
        db.flush()

        # Create OrderItem records, deduct available stock, and create an
        # active StockReservation for each line while locks are still held.
        # Everything commits atomically below.
        for product, item in locked_products:

            new_order_item = OrderItem(
                order_id=new_order.id,
                product_id=product.id,
                quantity=item.quantity,
                price=product.price
            )

            # Reduce available stock (atomic because the row is locked)
            product.stock -= item.quantity

            # Hold the deducted quantity in an active reservation until
            # payment is confirmed or the reservation expires.
            create_reservation(db, new_order.id, product.id, item.quantity)

            db.add(new_order_item)

        # Save everything: order, order items, stock changes and reservations
        # together. If anything fails above, db.rollback() undoes all of it.
        db.commit()

        db.refresh(new_order)

        return new_order

    except HTTPException:
        # Roll back any partial changes before re-raising the HTTP error.
        db.rollback()
        raise

    except IntegrityError:
        # Another request won the idempotency race. Re-fetch the winner's
        # order and return it (or 409 if the payload differs).
        db.rollback()
        if idempotency_key:
            existing = db.query(order).filter(
                order.user_id == current_user.id,
                order.idempotency_key == idempotency_key
            ).first()
            if existing:
                if existing.request_hash == request_hash:
                    return existing
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency-Key reused with different checkout items"
                )
        raise HTTPException(status_code=500, detail="Database integrity error")

    except Exception:
        # Roll back on unexpected errors so no partial state is saved.
        db.rollback()
        raise


@router.get("/", response_model=list[OrderOut])
def get_my_orders(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    orders = db.query(order).filter(
        order.user_id == current_user.id
    ).all()

    result = []
    for order_obj in orders:
        order_items = db.query(OrderItem).filter(
            OrderItem.order_id == order_obj.id
        ).all()

        items = []
        for item in order_items:
            product = db.query(Products).filter(
                Products.id == item.product_id
            ).first()
            items.append(OrderItemOut(
                product_id=item.product_id,
                product_name=product.name if product else "Unknown Product",
                quantity=item.quantity,
                price=item.price
            ))
        result.append(OrderOut(
            id=order_obj.id,
            user_id=order_obj.user_id,
            total_price=order_obj.total_price,
            status=order_obj.status,
            payment_status=order_obj.payment_status,
            created_at=order_obj.created_at,
            items=items
        ))

    return result


@router.get("/admin/orders", response_model=list[AdminOrderOut])
def get_all_orders_admin(
    db: Session = Depends(get_db),
    current_admin = Depends(get_current_admin)
):

    orders = db.query(order).all()
    result = []

    for order_obj in orders:
        user = db.query(User).filter(User.id == order_obj.user_id).first()
        order_items = db.query(OrderItem).filter(
            OrderItem.order_id == order_obj.id
        ).all()

        items = []
        for item in order_items:
            product = db.query(Products).filter(
                Products.id == item.product_id
            ).first()
            items.append(OrderItemOut(
                product_id=item.product_id,
                product_name=product.name if product else "Unknown Product",
                quantity=item.quantity,
                price=item.price
            ))

        result.append(AdminOrderOut(
            id=order_obj.id,
            user_id=order_obj.user_id,
            customer_email=user.email if user else "Unknown",
            total_price=order_obj.total_price,
            status=order_obj.status,
            payment_status=order_obj.payment_status,
            created_at=order_obj.created_at,
            items=items
        ))

    return result


@router.get("/{order_id}")
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    order_data = db.query(order).filter(
        order.id == order_id,
        order.user_id == current_user.id
    ).first()

    if not order_data:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    return order_data


@router.patch("/{order_id}/status")
def update_order_status(
    order_id: int,
    status_data: OrderStatusUpdate,
    db: Session = Depends(get_db),
    current_admin = Depends(get_current_admin)
):
    allowed_statuses = [
        "Payment Pending", "Confirmed", "Processing",
        "Shipped", "Delivered", "Cancelled",
    ]

    if status_data.status not in allowed_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status '{status_data.status}'. Allowed values: {allowed_statuses}"
        )

    order_data = db.query(order).filter(
        order.id == order_id
    ).first()

    if not order_data:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    # Cancelling an unpaid order releases active reservations and restores
    # stock exactly once. Paid orders must not use the unpaid release path,
    # so their stock is left intact (refund/return is out of scope).
    if status_data.status == "Cancelled" and order_data.payment_status != "Paid":
        release_reservations_for_order(db, order_id, new_status="released")

    order_data.status = status_data.status

    try:
        db.commit()
        db.refresh(order_data)
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    return order_data


@router.post("/admin/expire-reservations")
def trigger_expiry(
    db: Session = Depends(get_db),
    current_admin = Depends(get_current_admin)
):
    """Manually process expired stock reservations (restores stock and
    cancels unpaid orders). Callable for operational/maintenance use; a
    periodic scheduler is still recommended for cleanup between calls."""
    released = process_expired_reservations(db)
    return {"released": released}


@router.post("/admin/{order_id}/confirm-payment")
def admin_confirm_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_admin = Depends(get_current_admin)
):
    """Simulate successful payment confirmation (replaces the future Razorpay
    webhook). Marks payment Paid, confirms reservations (no stock restore),
    moves order to Confirmed."""
    order_obj = confirm_payment(db, order_id)
    if order_obj is None:
        raise HTTPException(status_code=404, detail="Order not found")
    db.commit()
    return order_obj


@router.post("/admin/{order_id}/fail-payment")
def admin_fail_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_admin = Depends(get_current_admin)
):
    """Simulate payment failure (replaces the future Razorpay webhook).
    Marks payment Failed, releases active reservations (restores stock),
    cancels the order."""
    order_obj = fail_payment(db, order_id)
    if order_obj is None:
        raise HTTPException(status_code=404, detail="Order not found")
    db.commit()
    return order_obj