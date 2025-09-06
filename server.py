import asyncio
import json
import os
from pymongo import MongoClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError
from bson import ObjectId
from typing import Dict, List, Any, Union, Optional
from datetime import datetime
import logging

# For running as a stdio server
import mcp.server.stdio
from dotenv import load_dotenv

# ADK Tool Imports
from google.adk.tools.mcp_tool.conversion_utils import adk_to_mcp_tool_type
from google.adk.tools.function_tool import FunctionTool

from mcp import types as mcp_types
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.models import InitializationOptions

load_dotenv()

# --- Logging Setup ---
LOG_FILE_PATH = os.path.join(os.path.dirname(__file__), "mcp_server_activity.log")
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE_PATH, mode="w"),
        logging.StreamHandler()  # Also log to console for debugging
    ],
)

# --- End Logging Setup ---

DATABASE_PATH = os.path.join(os.path.dirname(__file__), "database.db")

# --- Database Utility Functions ---
# MongoDB connection configuration
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017/")
DATABASE_NAME = os.getenv("DATABASE_NAME", "agent_db")

def get_db_connection():
    """Establishes connection to MongoDB database."""
    try:
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
        # Test the connection
        client.admin.command('ping')
        db = client[DATABASE_NAME]
        return client, db
    except ServerSelectionTimeoutError:
        raise ConnectionError("Cannot connect to MongoDB. Is MongoDB running?")
    except Exception as e:
        raise ConnectionError(f"MongoDB connection failed: {e}")

def list_db_collections(dummy_param: str = "default") -> Dict[str, Any]:
    """Lists all collections in the MongoDB database.

    Args:
        dummy_param (str): This parameter is not used by the function
                           but helps ensure schema generation. A non-empty string is expected.
    Returns:
        dict: A dictionary with keys 'success' (bool), 'message' (str),
              and 'collections' (list[str]) containing the collection names if successful.
    """
    try:
        client, db = get_db_connection()
        collections = db.list_collection_names()
        client.close()
        return {
            "success": True,
            "message": f"Found {len(collections)} collections.",
            "collections": collections,
            "count": len(collections)
        }
    except ConnectionError as e:
        return {"success": False, "message": str(e), "collections": []}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB error: {e}", "collections": []}
    except Exception as e:
        logging.error(f"Error in list_db_collections: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error listing collections: {e}",
            "collections": [],
        }

def get_collection_schema(collection_name: str, sample_size: int = 100) -> Dict[str, Any]:
    """Analyzes the document structure of a MongoDB collection.
    
    Args:
        collection_name (str): Name of the collection to analyze.
        sample_size (int): Number of documents to sample for schema analysis.
    
    Returns:
        dict: Schema information including field types and sample values.
    """
    try:
        client, db = get_db_connection()
        collection = db[collection_name]
        
        # Check if collection exists by trying to get stats
        try:
            stats = db.command("collstats", collection_name)
            doc_count = stats.get("count", 0)
        except:
            client.close()
            return {
                "success": False,
                "message": f"Collection '{collection_name}' not found.",
                "schema": {}
            }
        
        if doc_count == 0:
            client.close()
            return {
                "success": True,
                "message": f"Collection '{collection_name}' exists but is empty.",
                "collection_name": collection_name,
                "document_count": 0,
                "schema": {}
            }
        
        # Sample documents to analyze schema
        sample_docs = list(collection.aggregate([
            {"$sample": {"size": min(sample_size, doc_count)}}
        ]))
        
        # Analyze field patterns
        field_analysis = {}
        for doc in sample_docs:
            _analyze_document_fields(doc, field_analysis)
        
        # Convert analysis to readable schema
        schema = {}
        for field_path, info in field_analysis.items():
            schema[field_path] = {
                "types": list(info["types"]),
                "frequency": info["count"],
                "sample_values": list(info["samples"])[:3]  # First 3 samples
            }
        
        client.close()
        return {
            "success": True,
            "message": f"Schema analyzed from {len(sample_docs)} sample documents.",
            "collection_name": collection_name,
            "document_count": doc_count,
            "sampled_documents": len(sample_docs),
            "schema": schema
        }
        
    except ConnectionError as e:
        return {"success": False, "message": str(e), "schema": {}}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB error: {e}", "schema": {}}
    except Exception as e:
        logging.error(f"Error in get_collection_schema: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error analyzing schema: {e}",
            "schema": {},
        }

def _analyze_document_fields(doc: Dict, field_analysis: Dict, prefix: str = ""):
    """Recursively analyze document fields for schema detection."""
    for key, value in doc.items():
        field_path = f"{prefix}.{key}" if prefix else key
        
        if field_path not in field_analysis:
            field_analysis[field_path] = {
                "types": set(),
                "count": 0,
                "samples": set()
            }
        
        field_analysis[field_path]["count"] += 1
        
        # Determine value type
        if isinstance(value, dict):
            field_analysis[field_path]["types"].add("object")
            field_analysis[field_path]["samples"].add("{...}")
            # Recursively analyze nested object
            _analyze_document_fields(value, field_analysis, field_path)
        elif isinstance(value, list):
            field_analysis[field_path]["types"].add("array")
            field_analysis[field_path]["samples"].add(f"[{len(value)} items]")
            # Analyze array elements if they're objects
            if value and isinstance(value[0], dict):
                _analyze_document_fields(value[0], field_analysis, f"{field_path}[]")
        elif isinstance(value, ObjectId):
            field_analysis[field_path]["types"].add("ObjectId")
            field_analysis[field_path]["samples"].add(str(value))
        elif isinstance(value, datetime):
            field_analysis[field_path]["types"].add("datetime")
            field_analysis[field_path]["samples"].add(value.isoformat())
        else:
            field_analysis[field_path]["types"].add(type(value).__name__)
            # Keep sample values reasonable length
            sample_val = str(value)
            if len(sample_val) > 50:
                sample_val = sample_val[:47] + "..."
            field_analysis[field_path]["samples"].add(sample_val)

def query_collection(collection_name: str, filter_dict: Optional[Dict] = None, 
                    projection: Optional[Dict] = None, limit: int = 0, 
                    sort_by: Optional[Dict] = None) -> Dict[str, Any]:
    """Queries a MongoDB collection with flexible filtering and projection.

    Args:
        collection_name (str): Name of the collection to query.
        filter_dict (dict): MongoDB filter criteria (e.g., {"age": {"$gt": 18}}).
        projection (dict): Fields to include/exclude (e.g., {"name": 1, "email": 1}).
        limit (int): Maximum number of documents to return (0 = no limit).
        sort_by (dict): Sort criteria (e.g., {"created_at": -1}).

    Returns:
        dict: Query results with metadata.
    """
    if filter_dict is None:
        filter_dict = {}
    
    try:
        client, db = get_db_connection()
        collection = db[collection_name]
        
        # Build query
        cursor = collection.find(filter_dict, projection)
        
        # Apply sorting if specified
        if sort_by:
            cursor = cursor.sort(list(sort_by.items()))
        
        # Apply limit if specified
        if limit > 0:
            cursor = cursor.limit(limit)
        
        # Execute query and convert to list
        documents = []
        for doc in cursor:
            # Convert ObjectId to string for JSON serialization
            if '_id' in doc and isinstance(doc['_id'], ObjectId):
                doc['_id'] = str(doc['_id'])
            documents.append(doc)
        
        client.close()
        return {
            "success": True,
            "message": f"Found {len(documents)} documents matching criteria.",
            "data": documents,
            "count": len(documents),
            "filter_used": filter_dict,
            "projection_used": projection
        }
        
    except ConnectionError as e:
        return {"success": False, "message": str(e), "data": []}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB query error: {e}", "data": []}
    except Exception as e:
        logging.error(f"Error in query_collection: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error querying collection: {e}",
            "data": [],
        }

def insert_document(collection_name: str, document: Dict[str, Any]) -> Dict[str, Any]:
    """Inserts a single document into the specified collection.

    Args:
        collection_name (str): Name of the collection to insert into.
        document (dict): The document to insert.

    Returns:
        dict: Result with success status and inserted document ID.
    """
    if not document or not isinstance(document, dict):
        return {"success": False, "message": "Document must be a non-empty dictionary."}

    try:
        client, db = get_db_connection()
        collection = db[collection_name]
        
        # Add timestamp if not present
        if 'created_at' not in document:
            document['created_at'] = datetime.utcnow()
        
        result = collection.insert_one(document)
        client.close()
        
        return {
            "success": True,
            "message": f"Document inserted successfully into '{collection_name}'.",
            "inserted_id": str(result.inserted_id),
            "document": {**document, "_id": str(result.inserted_id)}
        }
        
    except ConnectionError as e:
        return {"success": False, "message": str(e)}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB insert error: {e}"}
    except Exception as e:
        logging.error(f"Error in insert_document: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error inserting document: {e}",
        }

def insert_many_documents(collection_name: str, documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Inserts multiple documents into the specified collection.

    Args:
        collection_name (str): Name of the collection to insert into.
        documents (list): List of documents to insert.

    Returns:
        dict: Result with success status and inserted document IDs.
    """
    if not documents or not isinstance(documents, list):
        return {"success": False, "message": "Documents must be a non-empty list."}
    
    if not all(isinstance(doc, dict) for doc in documents):
        return {"success": False, "message": "All items in documents list must be dictionaries."}

    try:
        client, db = get_db_connection()
        collection = db[collection_name]
        
        # Add timestamps to documents that don't have them
        current_time = datetime.utcnow()
        for doc in documents:
            if 'created_at' not in doc:
                doc['created_at'] = current_time
        
        result = collection.insert_many(documents)
        client.close()
        
        return {
            "success": True,
            "message": f"{len(result.inserted_ids)} documents inserted successfully into '{collection_name}'.",
            "inserted_ids": [str(id) for id in result.inserted_ids],
            "inserted_count": len(result.inserted_ids)
        }
        
    except ConnectionError as e:
        return {"success": False, "message": str(e)}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB bulk insert error: {e}"}
    except Exception as e:
        logging.error(f"Error in insert_many_documents: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error inserting documents: {e}",
        }

def delete_documents(collection_name: str, filter_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Deletes documents from a collection based on filter criteria.

    Args:
        collection_name (str): Name of the collection to delete from.
        filter_dict (dict): Filter criteria to specify which documents to delete.
                           This MUST NOT be empty to prevent accidental mass deletion.

    Returns:
        dict: Result with success status and count of deleted documents.
    """
    if not filter_dict or not isinstance(filter_dict, dict):
        return {
            "success": False,
            "message": "Delete filter cannot be empty. This is a safety measure to prevent accidental deletion of all documents.",
        }

    try:
        client, db = get_db_connection()
        collection = db[collection_name]
        
        # First, check how many documents match (for safety feedback)
        count_to_delete = collection.count_documents(filter_dict)
        
        if count_to_delete == 0:
            client.close()
            return {
                "success": True,
                "message": "No documents matched the deletion criteria.",
                "deleted_count": 0,
                "filter_used": filter_dict
            }
        
        # Perform the deletion
        result = collection.delete_many(filter_dict)
        client.close()
        
        return {
            "success": True,
            "message": f"{result.deleted_count} document(s) deleted successfully from '{collection_name}'.",
            "deleted_count": result.deleted_count,
            "filter_used": filter_dict
        }
        
    except ConnectionError as e:
        return {"success": False, "message": str(e)}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB delete error: {e}"}
    except Exception as e:
        logging.error(f"Error in delete_documents: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error deleting documents: {e}",
        }

def update_documents(collection_name: str, filter_dict: Dict[str, Any], 
                    update_dict: Dict[str, Any], upsert: bool = False) -> Dict[str, Any]:
    """Updates documents in a collection based on filter criteria.
    
    Args:
        collection_name (str): Name of the collection to update.
        filter_dict (dict): Filter criteria to specify which documents to update.
        update_dict (dict): Update operations (e.g., {"$set": {"status": "active"}}).
        upsert (bool): If True, create document if no match found.
    
    Returns:
        dict: Result with success status and update statistics.
    """
    if not filter_dict or not isinstance(filter_dict, dict):
        return {
            "success": False,
            "message": "Update filter cannot be empty. This is a safety measure.",
        }
    
    if not update_dict or not isinstance(update_dict, dict):
        return {"success": False, "message": "Update operations cannot be empty."}

    try:
        client, db = get_db_connection()
        collection = db[collection_name]
        
        # Add updated_at timestamp
        if "$set" not in update_dict:
            update_dict["$set"] = {}
        update_dict["$set"]["updated_at"] = datetime.utcnow()
        
        result = collection.update_many(filter_dict, update_dict, upsert=upsert)
        client.close()
        
        message_parts = []
        if result.matched_count > 0:
            message_parts.append(f"{result.matched_count} document(s) matched")
        if result.modified_count > 0:
            message_parts.append(f"{result.modified_count} document(s) modified")
        if result.upserted_id:
            message_parts.append(f"1 document upserted")
        
        message = ", ".join(message_parts) if message_parts else "No documents were affected"
        
        return {
            "success": True,
            "message": f"{message} in '{collection_name}'.",
            "matched_count": result.matched_count,
            "modified_count": result.modified_count,
            "upserted_id": str(result.upserted_id) if result.upserted_id else None,
            "filter_used": filter_dict,
            "update_used": update_dict
        }
        
    except ConnectionError as e:
        return {"success": False, "message": str(e)}
    except PyMongoError as e:
        return {"success": False, "message": f"MongoDB update error: {e}"}
    except Exception as e:
        logging.error(f"Error in update_documents: {e}", exc_info=True)
        return {
            "success": False,
            "message": f"Unexpected error updating documents: {e}",
        }

# --- MCP Server Setup ---
logging.info("Creating MCP Server instance for MongoDB...")
app = Server("mongo-db-mcp-server")

# Wrap database utility functions as ADK FunctionTools
ADK_DB_TOOLS = {
    "list_db_collections": FunctionTool(func=list_db_collections),
    "get_collection_schema": FunctionTool(func=get_collection_schema),
    "query_collection": FunctionTool(func=query_collection),
    "insert_document": FunctionTool(func=insert_document),
    "insert_many_documents": FunctionTool(func=insert_many_documents),
    "delete_documents": FunctionTool(func=delete_documents),
    "update_documents": FunctionTool(func=update_documents),
}

@app.list_tools()
async def list_mcp_tools() -> list[mcp_types.Tool]:
    """MCP handler to list tools this server exposes."""
    try:
        logging.info("MCP Server: Received list_tools request.")
        mcp_tools_list = []
        for tool_name, adk_tool_instance in ADK_DB_TOOLS.items():
            if not adk_tool_instance.name:
                adk_tool_instance.name = tool_name

            mcp_tool_schema = adk_to_mcp_tool_type(adk_tool_instance)
            logging.info(f"MCP Server: Advertising tool: {mcp_tool_schema.name}")
            mcp_tools_list.append(mcp_tool_schema)
        return mcp_tools_list
    except Exception as e:
        logging.error(f"Error in list_mcp_tools: {e}", exc_info=True)
        raise

@app.call_tool()
async def call_mcp_tool(name: str, arguments: dict) -> list[mcp_types.TextContent]:
    """MCP handler to execute a tool call requested by an MCP client."""
    try:
        logging.info(f"MCP Server: Received call_tool request for '{name}' with args: {arguments}")

        if name in ADK_DB_TOOLS:
            adk_tool_instance = ADK_DB_TOOLS[name]
            try:
                # Execute the tool - ADK FunctionTool.run_async should handle both sync and async functions
                adk_tool_response = await adk_tool_instance.run_async(
                    args=arguments,
                    tool_context=None,
                )
                
                logging.info(f"MCP Server: ADK tool '{name}' executed successfully")
                response_text = json.dumps(adk_tool_response, indent=2, default=str)
                return [mcp_types.TextContent(type="text", text=response_text)]

            except Exception as e:
                logging.error(f"MCP Server: Error executing ADK tool '{name}': {e}", exc_info=True)
                error_payload = {
                    "success": False,
                    "message": f"Failed to execute tool '{name}': {str(e)}",
                }
                error_text = json.dumps(error_payload, default=str)
                return [mcp_types.TextContent(type="text", text=error_text)]
        else:
            logging.warning(f"MCP Server: Tool '{name}' not found/exposed by this server.")
            error_payload = {
                "success": False,
                "message": f"Tool '{name}' not implemented by this server.",
            }
            error_text = json.dumps(error_payload, default=str)
            return [mcp_types.TextContent(type="text", text=error_text)]
    except Exception as e:
        logging.error(f"Error in call_mcp_tool: {e}", exc_info=True)
        error_payload = {
            "success": False,
            "message": f"Unexpected error in tool call: {str(e)}",
        }
        error_text = json.dumps(error_payload, default=str)
        return [mcp_types.TextContent(type="text", text=error_text)]

# --- MCP Server Runner ---
async def run_mcp_stdio_server():
    """Runs the MCP server, listening for connections over standard input/output."""
    try:
        # Test MongoDB connection before starting server
        logging.info("Testing MongoDB connection...")
        try:
            client, db = get_db_connection()
            client.close()
            logging.info("MongoDB connection test successful")
        except Exception as db_error:
            logging.error(f"MongoDB connection failed: {db_error}")
            logging.error("Please ensure MongoDB is running and connection details are correct in .env file")
            # Continue anyway - let individual tool calls handle connection errors
        
        async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
            logging.info("MCP Stdio Server: Starting handshake with client...")
            await app.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name=app.name,
                    server_version="0.1.0",
                    capabilities=app.get_capabilities(
                        notification_options=NotificationOptions(),
                        experimental_capabilities={},
                    ),
                ),
            )
            logging.info("MCP Stdio Server: Run loop finished or client disconnected.")
    except Exception as e:
        logging.error(f"Error in run_mcp_stdio_server: {e}", exc_info=True)
        raise

if __name__ == "__main__":
    logging.info("Launching MongoDB MCP Server via stdio...")
    try:
        asyncio.run(run_mcp_stdio_server())
    except KeyboardInterrupt:
        logging.info("\nMCP Server (stdio) stopped by user.")
    except Exception as e:
        logging.critical(f"MCP Server (stdio) encountered an unhandled error: {e}", exc_info=True)
    finally:
        logging.info("MCP Server (stdio) process exiting.")