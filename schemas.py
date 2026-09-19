from pydantic import BaseModel, EmailStr,Field

class UserCreate(BaseModel):
    email : EmailStr
    password : str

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


class OrderStatusUpdate(BaseModel):
    status:str