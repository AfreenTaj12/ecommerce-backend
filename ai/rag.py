from ai.faq_search import faq_collection
from ai.product_search import model
from ai.llm import ask_llm


def answer_faq_question(query: str):

    # Step 1: Convert customer question into embeddings
    query_embedding = model.encode(query).tolist()

    # Step 2: Retrieve relevant FAQ
    results = faq_collection.query(
        query_embeddings=[query_embedding],
        n_results=1
    )

    if not results["metadatas"] or not results["metadatas"][0]:
        return {
            "question": query,
            "answer": "Sorry, I couldn't find relevant information."
        }

    # Step 3: Get retrieved FAQ details
    faq = results["metadatas"][0][0]

    context = faq["answer"]

    # Step 4: Send retrieved information to Groq
    prompt = f"""
    You are an e-commerce customer support assistant.

    Answer the customer's question using ONLY the information below.

    Retrieved information:
    {context}

    Customer question:
    {query}

    If the information does not answer the question,
    say that you don't have enough information.
    """

    answer = ask_llm(prompt)

    return {
        "question": query,
        "retrieved_context": context,
        "category": faq["category"],
        "answer": answer
    }