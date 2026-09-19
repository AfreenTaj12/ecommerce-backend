from fastapi import APIRouter , Depends,HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import Products
from schemas import ProductCreate,ProductUpdate
from oauth2 import get_current_admin

print("PRODUCTS ROUTER LOADED")
print("ADMIN FUNCTION:", get_current_admin)


router = APIRouter(
    prefix="/products",
    tags=["Products"]
)

@router.post("/")
def create_product(
    product:ProductCreate,
    db: Session = Depends(get_db),
    current_admin = Depends(get_current_admin)
):

    new_product = Products(
        name= product.name,
        description = product.description,
        price = product.price,
        stock = product.stock,
        category=product.category
    )

    db.add(new_product)
    db.commit()
    db.refresh(new_product)

    return new_product

@router.get("/")
def get_products(
    search : str = None,
    min_price : int = None,
    max_price : int = None,
    db: Session = Depends(get_db)
):
    products = db.query(Products)
    if search:
        products = products.filter(
        Products.name.ilike(f"%{search}%")

        )
    if min_price:
        products = products.filter(
            Products.price>=min_price
        )
    if max_price:
        products = products.filter(
            Products.price<=max_price
        )

    


    return products.all()

@router.get("/{product_id}")
def get_product(
    product_id : int,
    db : Session = Depends(get_db)
):

    productSS = db.query(Products).filter(Products.id == product_id).first()
    if not productSS:
        raise HTTPException(
            status_code = 404,
            detail = "Product not found"
        )

    return productSS

@router.put("/{product_id}")
def update_product(
    product_id : int,
    product_data : ProductUpdate,
   db : Session = Depends(get_db),
   current_admin = Depends(get_current_admin)

):

    productHH = db.query(Products).filter(Products.id==product_id).first()

    if not productHH:
        raise HTTPException(
            status_code=404,
            detail="product not found"
        )

    productHH.name = product_data.name
    productHH.description = product_data.description
    productHH.price = product_data.price
    productHH.stock = product_data.stock
    productHH.category= product_data.category

    db.commit()
    db.refresh(productHH)

    return productHH

@router.delete("/{product_id}")
def delete_product(
    product_id : int,
    db:Session=Depends(get_db),
    current_admin = Depends(get_current_admin)
):

    productDD = db.query(Products).filter(Products.id==product_id).first()

    if not productDD:
        raise HTTPException(
            status_code=404,
            detail= "Product not found"
        )

    db.delete(productDD)
    db.commit()

    return {"Message" : "Product deleted successfully"}
