
#A model is a Python representation of a database table.For example, our User model will describe the users tableSQLAlchemy will use our Python model to create this table in PostgreSQL.

from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    ForeignKey,
    DateTime,
    JSON,
    UniqueConstraint,
    func,
)
from database import base


class User(base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)
    is_admin = Column(Boolean, default=False)
    
class Products(base):
    __tablename__ = "products"

    id = Column(Integer,primary_key=True)
    name = Column(String,nullable=False)
    description = Column(String)
    price = Column(Integer,nullable=False)
    stock = Column(Integer,nullable=False)
    category = Column(String, nullable=False)

    

class order(base):
    __tablename__ = "orders"

    id = Column(Integer,primary_key=True)
    user_id = Column(Integer,ForeignKey("users.id"),nullable=False)
    total_price=Column(Integer,nullable=False)

    # Fulfilment status: Payment Pending, Confirmed, Processing, Shipped,
    # Delivered, Cancelled. Separate from payment_status.
    status=Column(String,default="Payment Pending")

    # Payment status: Pending, Paid, Failed, Refunded. Separate from status.
    payment_status = Column(String, default="Pending")
    payment_id = Column(String, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Idempotency: unique per (user_id, idempotency_key). NULL keys (orders
    # created without the header) are allowed to repeat because PostgreSQL
    # treats NULLs as distinct in unique constraints.
    idempotency_key = Column(String, nullable=True)
    request_hash = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_orders_user_idempotency_key",
        ),
    )


class StockReservation(base):
    """Holds reserved stock for an unpaid order until payment is confirmed
    or the reservation expires. Products.stock is available stock; a
    reservation additionally holds quantity that is already deducted from
    Products.stock while active."""
    __tablename__ = "stock_reservations"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    reserved_quantity = Column(Integer, nullable=False)

    # active | confirmed | released | expired
    status = Column(String, nullable=False, default="active")

    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

class OrderItem(base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)

class Cart(base):
    __tablename__ = "carts"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True, index=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class CartItem(base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True, index=True)

    cart_id = Column(Integer, ForeignKey("carts.id"), nullable=False, index=True)

    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)

    quantity = Column(Integer, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Event(base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)

    event_id = Column(String, nullable=False, unique=True, index=True)

    event_type = Column(String, nullable=False)

    payload = Column(JSON, nullable=False)

    status = Column(String, nullable=False, default="pending")

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )