
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    server_file = Path(__file__).with_name("server.py")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(server_file)],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:

            await session.initialize()

            print("Connected to ShopMind MCP server!")

            # Discover available tools
            tools = await session.list_tools()

            print("\nAvailable MCP tools:")

            for tool in tools.tools:
                print("-", tool.name)

            # Execute product search
            result = await session.call_tool(
                "search_products",
                arguments={
                    "query": "running shoes",
                    "max_price": 2600
                }
            )

            print("\nProduct search result:")
            print(result)

            # Execute stock checking
            stock_result = await session.call_tool(
                "check_stock",
                arguments={
                    "product_id": 17
                }
            )

            print("\nStock checking result:")
            print(stock_result)


if __name__ == "__main__":
    asyncio.run(main())
