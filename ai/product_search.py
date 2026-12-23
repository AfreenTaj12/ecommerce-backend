
import os

from database import SessionLocal
from models import Products


def _create_mock_model():
    class _MockModel:
        def encode(self, text):
            import numpy as np
            return np.zeros(384)
    return _MockModel()


def _create_mock_client():
    class _MockCollection:
        def query(self, **kwargs):
            return {"metadatas": [[]], "distances": [[]]}

        def get(self, **kwargs):
            return {"ids": [], "embeddings": [], "metadatas": []}

    class _MockClient:
        def get_or_create_collection(self, name):
            return _MockCollection()

    return _MockClient()


if os.getenv("SENTENCE_TRANSFORMERS_MOCK") == "true":
    model = _create_mock_model()
    client = _create_mock_client()
else:
    import chromadb
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("all-MiniLM-L6-v2")
    client = chromadb.PersistentClient(path="./chroma_db")

collection = client.get_or_create_collection(name="products")

def recommend_products(product_id: int, n_results: int = 4):
    results = collection.get(
        ids=[str(product_id)],
        include=["embeddings", "metadatas"]
    )

    if not results["ids"]:
        return []

    product_embedding = results["embeddings"][0]
    product_category = results["metadatas"][0]["category"]

    recommendations = collection.query(
        query_embeddings=[product_embedding],
        n_results=n_results + 1,
        where={"category": product_category}
    )

    recommended_products = []

    for product in recommendations["metadatas"][0]:
        if product["product_id"] != product_id:
            recommended_products.append(product)

    return recommended_products[:n_results]


def index_products():

    db = SessionLocal()

    try:
        products = db.query(Products).all()

        if not products:
            print("No products found in database.")
            return

        documents = []
        ids = []
        metadatas = []

        for product in products:

            product_text = (
                f"Product name: {product.name}\n"
                f"Category: {product.category}\n"
                f"Description: {product.description or ''}"
            )

            documents.append(product_text)
            ids.append(str(product.id))

            metadatas.append({
                "product_id": product.id,
                "name": product.name,
                "category": product.category,
                "price": product.price
            })

        # Remove old indexed products
        collection.delete(
            where={"product_id": {"$ne": -1}}
        )

        # Index the current PostgreSQL products
        embeddings = model.encode(documents).tolist()

        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas
        )

        print(f"Successfully indexed {len(products)} products!")
        print("ChromaDB synchronized with PostgreSQL!")

    finally:
        db.close()


if __name__ == "__main__":
    index_products()
