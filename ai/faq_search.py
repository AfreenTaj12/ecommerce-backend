from ai.product_search import model
import chromadb

client = chromadb.PersistentClient(path="./chroma_db")

faq_collection = client.get_or_create_collection(
    name="faqs"
)

faqs = [
    {
        "id": "faq_1",
        "question": "What is your return policy?",
        "answer": "Products can be returned within 7 days of delivery.",
        "category": "Returns"
    },
    {
        "id": "faq_2",
        "question": "How long does delivery take?",
        "answer": "Delivery usually takes 3 to 5 business days.",
        "category": "Delivery"
    },
    {
        "id": "faq_3",
        "question": "Can I cancel my order?",
        "answer": "Orders can be cancelled before they are shipped.",
        "category": "Cancellation"
    },
    {
        "id": "faq_4",
        "question": "What payment methods are accepted?",
        "answer": "We accept credit cards, debit cards and UPI.",
        "category": "Payments"
    }
]

def index_faqs():
    questions = [faq["question"] for faq in faqs]

    embeddings = model.encode(questions).tolist()

    faq_collection.upsert(
        ids=[faq["id"] for faq in faqs],
        documents=questions,
        embeddings=embeddings,
        metadatas=[
            {
                "answer": faq["answer"],
                "category": faq["category"]
            }
            for faq in faqs
        ]
    )

    print(f"Successfully indexed {len(faqs)} FAQs!")

if __name__ == "__main__":
    index_faqs()
