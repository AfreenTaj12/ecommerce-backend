
from langchain_core.tools import tool
from ai.product_search import collection, model
from database import SessionLocal
from models import Products, order


@tool
def search_products(query: str, max_price: int = None) -> dict:
    """Search products semantically and retrieve their current prices from PostgreSQL."""

    query_embedding = model.encode(query).tolist()

    # Search ChromaDB for semantically similar products.
    # We will apply the budget using current PostgreSQL prices.
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=10
    )

    db = SessionLocal()

    try:
        products = []
        query_words = query.lower().split()

        product_keywords = [
            "headphones", "shoes", "sneakers", "running", "laptop"
        ]

        requested_type = next(
            (word for word in product_keywords if word in query_words),
            None
        )

        if requested_type == "running":
            requested_type = "shoes"

        for metadata, distance in zip(
            results["metadatas"][0],
            results["distances"][0]
        ):
            if distance > 1.25:
                continue

            product_id = metadata["product_id"]

            product_name = metadata["name"].lower()

            if requested_type:
                if requested_type == "shoes":
                    if "shoes" not in product_name and "sneakers" not in product_name:
                        continue
                elif requested_type not in product_name:
                    continue

            # Fetch the latest product information from PostgreSQL.
            product = db.query(Products).filter(
                Products.id == product_id
            ).first()

            if not product:
                continue

            # Apply budget using the current database price.
            if max_price is not None and product.price > max_price:
                continue

            products.append({
                "product_id": product.id,
                "name": product.name,
                "category": metadata["category"],
                "price": float(product.price)
            })

        return {
            "products": products,
            "message": "No matching products found."
            if not products else "Matching products found."
        }

    finally:
        db.close()



@tool
def check_stock(product_id: int) -> dict:
    """
    Check the current stock quantity of a product
    using its product ID.
    """

    db = SessionLocal()

    try:
        product = db.query(Products).filter(
            Products.id == product_id
        ).first()

        if not product:
            return {
                "error": "Product not found."
            }

        return {
            "product_id": product.id,
            "name": product.name,
            "stock": product.stock,
            "available": product.stock > 0
        }

    finally:
        db.close()





def get_order_history(user_id: int) -> dict:
    """
    Retrieve all orders belonging to a specific authenticated user.
    """

    db = SessionLocal()

    try:
        orders = db.query(order).filter(
            order.user_id == user_id
        ).all()

        if not orders:
            return {
                "orders": [],
                "message": "No previous orders found."
            }

        return {
            "orders": [
                {
                    "order_id": item.id,
                    "total_price": item.total_price,
                    "status": item.status
                }
                for item in orders
            ]
        }

    finally:
        db.close()
