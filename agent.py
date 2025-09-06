from pathlib import Path
from google.adk.agents import Agent
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset, StdioServerParameters
from .prompt import DB_MCP_PROMPT

# IMPORTANT: Dynamically compute the absolute path to your server.py script
PATH_TO_YOUR_MCP_SERVER_SCRIPT = str((Path(__file__).parent / "server.py").resolve())


root_agent = Agent(
    model="gemini-2.0-flash",
    name="db_mcp_client_agent", 
    instruction=DB_MCP_PROMPT,
    tools=[
        MCPToolset(
    connection_params=StdioServerParameters(
        command="python",
        args=[PATH_TO_YOUR_MCP_SERVER_SCRIPT],
    ),
    tool_filter=[
        'list_db_collections', 
        'get_collection_schema', 
        'query_collection',
        'insert_document',
        'delete_documents'
    ]
)
    ],
)