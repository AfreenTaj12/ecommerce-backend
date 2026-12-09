
import re
from ai.product_search import collection, model

conversations = {}


def extract_budget(query: str):
    pattern = r"(?:under|below|less than|within)\s*₹?\s*([\d,]+)"

    match = re.search(pattern, query, re.IGNORECASE)

    if match:
        budget = match.group(1).replace(",", "")
        return int(budget)

    return None


def detect_category(query: str):

    query = query.lower()

    category_keywords = {
        "Footwear": ["shoes", "sneakers", "footwear"],
        "Electronics": [
            "laptop", "computer", "headphones",
            "speaker", "mouse", "phone"
        ],
        "Beauty": [
            "skincare", "moisturizer", "serum",
            "sunscreen", "facewash"
        ],
        "Clothing": [
            "clothes", "shirt", "t-shirt",
            "jeans", "hoodie"
        ],
        "Home & Kitchen": [
            "bottle", "lamp", "frying pan"
        ]
    }

    for category, keywords in category_keywords.items():
        if any(keyword in query for keyword in keywords):
            return category

    return None


def detect_product_type(query: str):

    query = query.lower()

    product_keywords = [
        "headphones",
        "running shoes",
        "shoes",
        "laptop",
        "sneakers",
        "speaker",
        "mouse",
        "moisturizer",
        "serum",
        "sunscreen",
        "t-shirt",
        "jeans",
        "hoodie",
        "water bottle",
        "desk lamp",
        "frying pan"
    ]

    for keyword in product_keywords:
        if keyword in query:
            return keyword

    return None


def shopping_assistant(query: str):

    budget = extract_budget(query)
    category = detect_category(query)
    product_type = detect_product_type(query)

    query_embedding = model.encode(query).tolist()

    search_conditions = []

    if budget is not None:
        search_conditions.append({
            "price": {"$lte": budget}
        })

    if category is not None:
        search_conditions.append({
            "category": category
        })

    search_filter = None

    if len(search_conditions) == 1:
        search_filter = search_conditions[0]

    elif len(search_conditions) > 1:
        search_filter = {
            "$and": search_conditions
        }

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=10,
        where=search_filter
    )

    recommendations = []

    for metadata, distance in zip(
        results["metadatas"][0],
        results["distances"][0]
    ):

        product_name = metadata["name"].lower()

        if distance <= 1.25:

            if product_type is not None:
                if product_type not in product_name:
                    continue

            recommendations.append({
                **metadata,
                "distance": round(float(distance), 3)
            })

    return {
        "customer_query": query,
        "budget": budget,
        "category": category,
        "product_type": product_type,
        "recommendations": recommendations
    }
