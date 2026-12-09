
# ShopMind AI – AI-Powered E-commerce Shopping Assistant

ShopMind AI is an AI-powered e-commerce shopping assistant built using Python, FastAPI, PostgreSQL, and Large Language Models (LLMs). It helps customers discover products, search using natural language, check product availability, and get answers to frequently asked questions.

## Features

### Generative AI
- Integrated GPT-OSS 20B through the Groq API.
- Conversational shopping assistant for customer queries.
- LangGraph-based AI agent.
- Tool calling for product search and stock checking.

### Semantic Search and RAG
- Generated text embeddings using Sentence Transformers.
- Stored and retrieved vector embeddings using ChromaDB.
- Implemented semantic product search using vector similarity.
- Built FAQ retrieval and Retrieval-Augmented Generation (RAG) workflows.
- Implemented custom and LangChain-based retrieval pipelines.

### Backend Development
- REST APIs using FastAPI.
- PostgreSQL database integration using SQLAlchemy.
- JWT-based user authentication and authorization.
- Product management and search.
- Order creation, order history, and stock management.
- Request and response validation using Pydantic.

## Technology Stack

- **Language:** Python, SQL
- **Backend:** FastAPI, SQLAlchemy
- **Database:** PostgreSQL
- **LLM:** GPT-OSS 20B
- **Inference Provider:** Groq API
- **AI Frameworks:** LangChain, LangGraph
- **Embeddings:** Sentence Transformers
- **Vector Database:** ChromaDB
- **Authentication:** JWT
- **Frontend:** HTML, CSS, JavaScript

## AI Architecture

1. Customer submits a natural-language query through the frontend.
2. FastAPI receives the request and passes it to the AI workflow.
3. The LangGraph agent determines whether product search or stock-checking tools are needed.
4. Retrieval components use embeddings and ChromaDB to find relevant product or FAQ information.
5. The LLM generates a conversational response using the available context.
6. The backend returns the response to the frontend.

## Project Structure

```text
ecommercebackend/
│
├── ai/
│   ├── agent.py
│   ├── agent_tools.py
│   ├── faq_search.py
│   ├── langchain_rag.py
│   ├── llm.py
│   ├── product_search.py
│   ├── rag.py
│   └── shopping_assistant.py
│
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
│
├── routers/
├── tests/
├── main.py
├── models.py
├── schemas.py
├── database.py
├── oauth2.py
├── requirements.txt
└── README.md
```

## Setup Instructions

### 1. Clone the repository

```bash
git clone https://github.com/AfreenTaj12/ecommerce-backend.git
cd ecommerce-backend
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

Activate it on Windows:

```powershell
venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root with:

```env
DATABASE_URL=your_postgresql_connection_string
JWT_SECRET=your_jwt_secret
GROQ_API_KEY=your_groq_api_key
```

Use your own credentials. Never commit the `.env` file.

### 5. Start the backend

```bash
uvicorn main:app --reload
```

Backend documentation:

`http://127.0.0.1:8000/docs`

### 6. Run the frontend

Open the frontend folder using VS Code Live Server, or run:

```bash
python -m http.server 5500 --directory frontend
```

Then open:

`http://127.0.0.1:5500/`

## Future Improvements

- Improve AI response evaluation and reliability.
- Add more application-controlled agent tools.
- Improve error handling and automated testing.
- Add further safeguards for AI-powered operations.
