from datetime import datetime

from pydantic import BaseModel, EmailStr,Field

# Order fulfilment statuses (separate from payment_status).
ALLOWED_ORDER_STATUSES = ["Payment Pending", "Confirmed", "Processing", "Shipped", "Delivered", "Cancelled"]

# Payment statuses (separate from fulfilment status).
ALLOWED_PAYMENT_STATUSES = ["Pending", "Paid", "Failed", "Refunded"]


class OrderStatusUpdate(BaseModel):
    status: str

class UserCreate(BaseModel):
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email : EmailStr
    password : str

class UserOut(BaseModel):
    id : int
    email : EmailStr
    is_admin : bool

class ProductCreate(BaseModel):
    name: str
    description: str
    price: int = Field(gt=0)
    stock: int = Field(ge=0)
    category: str


class ProductUpdate(BaseModel):
    name: str
    description: str
    price: int = Field(gt=0)
    stock: int = Field(ge=0)
    category: str


class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)


class OrderCreate(BaseModel):
    items: list[OrderItemCreate]


class CartItemCreate(BaseModel):
    product_id: int
    quantity: int = Field(gt=0)


class CartItemUpdate(BaseModel):
    quantity: int = Field(gt=0)


class CartItemOut(BaseModel):
    id: int
    product_id: int
    quantity: int
    product_name: str
    product_price: int

    class Config:
        from_attributes = True


class CartOut(BaseModel):
    id: int
    user_id: int
    items: list[CartItemOut]
    total_price: int

    class Config:
        from_attributes = True


class OrderItemOut(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    price: int

    class Config:
        from_attributes = True


class OrderOut(BaseModel):
    id: int
    user_id: int
    total_price: int
    status: str
    payment_status: str
    created_at: datetime | None = None
    items: list[OrderItemOut]

    class Config:
        from_attributes = True


class AdminOrderItemOut(OrderItemOut):
    pass


class AdminOrderOut(BaseModel):
    id: int
    user_id: int
    customer_email: EmailStr
    total_price: int
    status: str
    payment_status: str
    created_at: datetime | None = None
    items: list[AdminOrderItemOut]

    class Config:
        from_attributes = True