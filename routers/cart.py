from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import Cart, CartItem, Products
from schemas import CartItemCreate, CartItemUpdate, CartItemOut, CartOut
from oauth2 import get_current_user


router = APIRouter(
    prefix="/cart",
    tags=["Cart"]
)


def _get_or_create_cart(db: Session, user_id: int) -> Cart:
    cart = db.query(Cart).filter(Cart.user_id == user_id).first()
    if cart is None:
        cart = Cart(user_id=user_id)
        db.add(cart)
        db.flush()
    return cart


@router.get("/", response_model=CartOut)
def get_cart(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    cart = _get_or_create_cart(db, current_user.id)

    items = db.query(CartItem).filter(
        CartItem.cart_id == cart.id
    ).all()

    item_outs = []
    total_price = 0
    for item in items:
        product = db.query(Products).filter(
            Products.id == item.product_id
        ).first()
        if product is None:
            continue
        item_outs.append(CartItemOut(
            id=item.id,
            product_id=product.id,
            quantity=item.quantity,
            product_name=product.name,
            product_price=product.price
        ))
        total_price += product.price * item.quantity

    return CartOut(
        id=cart.id,
        user_id=cart.user_id,
        items=item_outs,
        total_price=total_price
    )


@router.post("/add", response_model=CartOut)
def add_to_cart(
    item_data: CartItemCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    # Validate product exists
    product = db.query(Products).filter(
        Products.id == item_data.product_id
    ).first()

    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found"
        )

    cart = _get_or_create_cart(db, current_user.id)

    # Check for existing cart item for this product
    existing_item = db.query(CartItem).filter(
        CartItem.cart_id == cart.id,
        CartItem.product_id == item_data.product_id
    ).first()

    try:
        if existing_item:
            existing_item.quantity += item_data.quantity
            db.add(existing_item)
        else:
            new_item = CartItem(
                cart_id=cart.id,
                product_id=item_data.product_id,
                quantity=item_data.quantity
            )
            db.add(new_item)

        db.commit()

    except Exception:
        db.rollback()
        raise

    return get_cart(db=db, current_user=current_user)


@router.put("/items/{item_id}", response_model=CartOut)
def update_cart_item(
    item_id: int,
    item_data: CartItemUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    cart = _get_or_create_cart(db, current_user.id)

    item = db.query(CartItem).filter(
        CartItem.id == item_id,
        CartItem.cart_id == cart.id
    ).first()

    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart item not found"
        )

    try:
        item.quantity = item_data.quantity
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_cart(db=db, current_user=current_user)


@router.delete("/items/{item_id}", response_model=CartOut)
def remove_cart_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    cart = _get_or_create_cart(db, current_user.id)

    item = db.query(CartItem).filter(
        CartItem.id == item_id,
        CartItem.cart_id == cart.id
    ).first()

    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart item not found"
        )

    try:
        db.delete(item)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_cart(db=db, current_user=current_user)


@router.delete("/", response_model=CartOut)
def clear_cart(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    cart = _get_or_create_cart(db, current_user.id)

    try:
        db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
        db.commit()
    except Exception:
        db.rollback()
        raise

    return get_cart(db=db, current_user=current_user)
