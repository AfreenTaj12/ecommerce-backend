from database import SessionLocal
from models import Products

new_products = [
    {
        "name": "Samsung Galaxy Smartphone",
        "description": "Android smartphone with high resolution camera and long lasting battery.",
        "price": 18000,
        "stock": 20,
        "category": "Electronics"
    },
    {
        "name": "Lenovo IdeaPad Laptop",
        "description": "Laptop suitable for students, office work and everyday computing.",
        "price": 45000,
        "stock": 10,
        "category": "Electronics"
    },
    {
        "name": "JBL Bluetooth Speaker",
        "description": "Portable wireless speaker with clear sound and deep bass.",
        "price": 2500,
        "stock": 25,
        "category": "Electronics"
    },
    {
        "name": "Logitech Wireless Mouse",
        "description": "Ergonomic wireless mouse for laptops and desktop computers.",
        "price": 800,
        "stock": 30,
        "category": "Electronics"
    },
    {
        "name": "Adidas Running Shoes",
        "description": "Lightweight running shoes designed for jogging and daily workouts.",
        "price": 3500,
        "stock": 15,
        "category": "Footwear"
    },
    {
        "name": "Puma Casual Sneakers",
        "description": "Comfortable casual sneakers for everyday walking and outdoor use.",
        "price": 2800,
        "stock": 18,
        "category": "Footwear"
    },
    {
        "name": "Neutrogena Sunscreen",
        "description": "Lightweight sunscreen for daily sun protection.",
        "price": 650,
        "stock": 40,
        "category": "Beauty"
    },
    {
        "name": "Cetaphil Moisturizer",
        "description": "Gentle moisturizing cream for dry and sensitive skin.",
        "price": 550,
        "stock": 35,
        "category": "Beauty"
    },
    {
        "name": "Vitamin C Face Serum",
        "description": "Facial serum for a bright and hydrated skincare routine.",
        "price": 750,
        "stock": 25,
        "category": "Beauty"
    },
    {
        "name": "Cotton T-Shirt",
        "description": "Soft breathable cotton T-shirt for comfortable everyday wear.",
        "price": 499,
        "stock": 50,
        "category": "Clothing"
    },
    {
        "name": "Blue Denim Jeans",
        "description": "Classic blue denim jeans suitable for casual everyday outfits.",
        "price": 1299,
        "stock": 30,
        "category": "Clothing"
    },
    {
        "name": "Casual Hoodie",
        "description": "Warm comfortable hoodie for casual wear during cool weather.",
        "price": 1499,
        "stock": 20,
        "category": "Clothing"
    },
    {
        "name": "Stainless Steel Water Bottle",
        "description": "Reusable insulated water bottle that keeps drinks cool or warm.",
        "price": 699,
        "stock": 40,
        "category": "Home & Kitchen"
    },
    {
        "name": "LED Desk Lamp",
        "description": "Adjustable LED study lamp for reading and working at a desk.",
        "price": 999,
        "stock": 20,
        "category": "Home & Kitchen"
    },
    {
        "name": "Non Stick Frying Pan",
        "description": "Non stick cooking pan suitable for everyday home cooking.",
        "price": 1199,
        "stock": 15,
        "category": "Home & Kitchen"
    }
]

db = SessionLocal()

try:
    # Standardize the existing Facewash category
    facewash = db.query(Products).filter(
        Products.name.ilike("facewash")
    ).first()

    if facewash:
        facewash.category = "Beauty"

    added = 0

    for item in new_products:
        existing = db.query(Products).filter(
            Products.name == item["name"]
        ).first()

        if existing:
            continue

        db.add(Products(**item))
        added += 1

    db.commit()
    print(f"Successfully added {added} products!")

except Exception as e:
    db.rollback()
    print("Error:", e)

finally:
    db.close()