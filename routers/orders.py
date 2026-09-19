from fastapi import APIRouter, Depends, HTTPException

from sqlalchemy.orm import Session

from database import get_db

from oauth2 import get_current_user,get_current_admin

from models import order, Products, OrderItem

from schemas import OrderCreate,OrderStatusUpdate


router = APIRouter(
    prefix="/orders",
    tags=["Orders"]
)


@router.post("/")
def create_order(
    order_data: OrderCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    total_price = 0

    # Check every product in the order
    for item in order_data.items:

        product = db.query(Products).filter(
            Products.id == item.product_id
        ).first()

        # Check if product exists
        if not product:
            raise HTTPException(
                status_code=404,
                detail="Product not found"
            )

        # Check stock
        if product.stock < item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough stock for {product.name}"
            )

        # Calculate price for this item
        item_total = product.price * item.quantity

        # Add to total order price
        total_price += item_total

    # Create the main order
    new_order = order(
        user_id=current_user.id,
        total_price=total_price
    )

    db.add(new_order)

    # Get the generated order ID
    db.flush()

    # Create OrderItem records
    for item in order_data.items:

        product = db.query(Products).filter(
            Products.id == item.product_id
        ).first()

        new_order_item = OrderItem(
            order_id=new_order.id,
            product_id=product.id,
            quantity=item.quantity,
            price=product.price
        )

        # Reduce product stock
        product.stock -= item.quantity

        db.add(new_order_item)

    # Save everything
    db.commit()

    db.refresh(new_order)

    return new_order


@router.get("/")
def get_my_orders(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):

    orders = db.query(order).filter(
        order.user_id == current_user.id
    ).all()

    return orders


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
    order_data = db.query(order).filter(
        order.id == order_id
    ).first()

    if not order_data:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    order_data.status = status_data.status

    db.commit()
    db.refresh(order_data)

    return order_data