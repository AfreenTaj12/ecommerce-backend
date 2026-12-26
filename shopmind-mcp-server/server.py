
import sys
from pathlib import Path

# Add the ShopMind project root to Python's import path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from mcp.server.fastmcp import FastMCP
from ai.agent_tools import (
    search_products as shopmind_search_products,
    check_stock as shopmind_check_stock,
)

mcp = FastMCP("ShopMind Shopping Server")


@mcp.tool()
def search_products(query: str, max_price: int | None = None) -> dict:
    """Search ShopMind products using semantic search."""
    return shopmind_search_products.invoke({
        "query": query,
        "max_price": max_price
    })


@mcp.tool()
def check_stock(product_id: int) -> dict:
    """Check current product stock using PostgreSQL."""
    return shopmind_check_stock.invoke({
        "product_id": product_id
    })


if __name__ == "__main__":
    mcp.run(transport="stdio")
