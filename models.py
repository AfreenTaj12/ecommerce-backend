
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
    status=Column(String,default="Pending")

class OrderItem(base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)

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