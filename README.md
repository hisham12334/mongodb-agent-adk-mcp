# MongoDB Agent - ADK MCP Integration

A MongoDB database assistant built with Google's Agent Development Kit (ADK) and Model Context Protocol (MCP) that provides intelligent database operations through natural language interactions.

## Overview

This project demonstrates how to create an AI agent that can interact with MongoDB databases using the ADK framework and MCP tools. The agent can perform various database operations including querying, inserting, updating, and deleting documents through conversational interfaces.

## Features

- **Database Operations**: List collections, analyze schemas, query data, insert/update/delete documents
- **Natural Language Interface**: Interact with MongoDB using plain English commands
- **Schema Analysis**: Automatically analyze and understand document structures
- **Safety Features**: Built-in safeguards to prevent accidental data loss
- **Real-time Logging**: Comprehensive logging for debugging and monitoring

## Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   ADK Agent     │───▶│   MCP Server    │───▶│   MongoDB       │
│   (agent.py)    │    │   (server.py)   │    │   Database      │
└─────────────────┘    └─────────────────┘    └─────────────────┘
```

## Available Tools

1. **list_db_collections**: List all collections in the database
2. **get_collection_schema**: Analyze document structure and field types
3. **query_collection**: Query documents with MongoDB filter syntax
4. **insert_document**: Insert single documents with automatic timestamps
5. **insert_many_documents**: Bulk insert multiple documents
6. **update_documents**: Update documents using MongoDB operators
7. **delete_documents**: Delete documents with safety filters

## Setup

### Prerequisites

- Python 3.8+
- MongoDB server running locally or remotely
- Google ADK installed
- Required Python packages: `pymongo`, `python-dotenv`, `mcp`

### Installation

1. Clone this repository
2. Install dependencies:
   ```bash
   pip install pymongo python-dotenv mcp google-adk
   ```

3. Configure environment variables in `.env`:
   ```
   GOOGLE_API_KEY=your_google_api_key_here
   MONGODB_URI=mongodb://localhost:27017/
   DATABASE_NAME=agent_db
   ```

4. Ensure MongoDB is running on your system

### Usage

Run the agent web interface:
```bash
adk web --port 9000
```

Then navigate to `http://localhost:9000` and start interacting with your MongoDB database through natural language.

## Example Interactions

- "List all collections in the database"
- "Show me the schema of the users collection"
- "Find all users where age is greater than 25"
- "Insert a new user with name John and age 30"
- "Update all users in New York to set status as active"

## Known Issues & Limitations

### Current Flows/Issues:

1. **TaskGroup Error**: When sending inputs through the web interface, the agent may encounter unhandled async exceptions resulting in `{"error": "unhandled errors in a TaskGroup (1 sub-exception)"}`. This appears to be related to async task management in the MCP communication layer.

2. **Tool Filter Mismatch**: The `agent.py` tool filter doesn't include all available tools (`insert_many_documents` and `update_documents` are missing from the filter but available in the server).

3. **Connection Handling**: The MCP server connection may terminate unexpectedly after initialization, requiring investigation of the stdio communication protocol.

4. **Error Propagation**: Async errors in tool execution may not be properly caught and handled, leading to TaskGroup exceptions.

### Potential Solutions:

- Review async/await patterns in MCP tool execution
- Ensure proper exception handling in TaskGroup contexts
- Verify MCP protocol compliance and message formatting
- Add comprehensive error logging for async operations

## File Structure

```
MongoDB_Agent/
├── __init__.py          # Package initialization
├── agent.py             # Main ADK agent configuration
├── server.py            # MCP server with MongoDB tools
├── prompt.py            # Agent instructions and prompts
├── test_mcp.py          # MCP server testing utilities
├── .env                 # Environment configuration
└── README.md            # This file
```

## Development

### Testing

Use the included test script to verify MCP server functionality:
```bash
python test_mcp.py
```

### Debugging

Check the MCP server logs in `mcp_server_activity.log` for detailed execution information.

## Contributing

This project is in active development. Known issues are documented above. Contributions to resolve the TaskGroup error and improve async handling are welcome.

## License

MIT License - See LICENSE file for details.