from dotenv import load_dotenv

from langchain_groq import ChatGroq
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.prompts import ChatPromptTemplate

load_dotenv()

# Connect to the existing FAQ embeddings model
embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

# Connect to the existing ChromaDB FAQ collection
vector_store = Chroma(
    collection_name="faqs",
    embedding_function=embeddings,
    persist_directory="./chroma_db"
)

# Connect Groq LLM
llm = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0.2
)

# Create prompt template
prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        """You are an e-commerce customer support assistant.
        Answer using only the retrieved information.
        If the information is insufficient, say you don't know."""
    ),
    (
        "human",
        """Retrieved information:
        {context}

        Customer question:
        {question}"""
    )
])


def answer_faq_with_langchain(query: str):

    # Retrieve relevant FAQ
    documents = vector_store.similarity_search(
        query,
        k=1
    )

    if not documents:
        return {
            "question": query,
            "answer": "I couldn't find relevant information."
        }

    context = documents[0].metadata.get("answer", "")

    # Generate answer using LangChain and Groq
    messages = prompt.format_messages(
        context=context,
        question=query
    )

    response = llm.invoke(messages)

    return {
        "question": query,
        "retrieved_context": context,
        "category": documents[0].metadata.get("category"),
        "answer": response.content
    }