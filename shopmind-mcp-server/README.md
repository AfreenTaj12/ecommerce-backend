
# ShopMind MCP Server

An MCP (Model Context Protocol) server that connects ShopMind AI's e-commerce backend to AI assistants such as GitHub Copilot.

It allows AI assistants to discover products using semantic search and check real-time product availability through ShopMind's backend.

## Features

- Semantic product search using ChromaDB.
- Natural-language product discovery using Sentence Transformers.
- Product budget filtering using current PostgreSQL prices.
- Product stock checking using PostgreSQL.
- Integration with AI clients through MCP.
- Compatible with VS Code GitHub Copilot Agent.

## Tech Stack

- Python
- Model Context Protocol (MCP)
- FastMCP
- FastAPI backend integration
- ChromaDB
- Sentence Transformers
- PostgreSQL
- SQLAlchemy
- LangChain

## Available MCP Tools

### 1. search_products

Searches for products based on semantic similarity.

Inputs:
- `query`: Product search query.
- `max_price`: Optional maximum budget.

Returns matching products with their current prices.

### 2. check_stock

Checks product availability using PostgreSQL.

Input:
- `product_id`: Product ID.

Returns:
- Product name
- Product ID
- Stock quantity
- Availability status

## Project Structure

shopmind-mcp-server/
- server.py
- test_client.py
- .venv/

## Architecture

AI Assistant (VS Code Copilot)
        |
        v
ShopMind MCP Server
        |
        v
ShopMind AI Backend
        |
        +---- ChromaDB
        |
        +---- PostgreSQL

## Testing

Run the MCP test client:

```bash
python shopmind-mcp-server/test_client.py
```

The test client connects to the MCP server and verifies product search and stock checking.

## Example

User request:

"Find running shoes under ₹2,600 and check availability."

Expected product result:

- Product: Nike Running Shoes
- Price: ₹2,500
- Product ID: 17
- Stock: 15

## Integration

The MCP server can be configured in VS Code using an MCP configuration file and connected to GitHub Copilot Agent.

## Important Notes

- PostgreSQL is the source of truth for current product prices and stock.
- ChromaDB is used for semantic product retrieval.
- This project currently exposes product search and stock-checking tools.
- It does not place orders or process payments through MCP.
