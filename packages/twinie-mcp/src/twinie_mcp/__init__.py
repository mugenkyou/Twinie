"""twinie-mcp: launcher for the Twinie MCP server. The implementation is twinie.integrations.mcp."""
from twinie.integrations.mcp.server import create_server, main

__all__ = ["create_server", "main"]
