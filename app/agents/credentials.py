"""MCP connection check for assistant clients."""
from __future__ import annotations

import logging
from typing import Any

from mcp.server.fastmcp import Context

from app.mcp_server.server import mcp

logger = logging.getLogger("nimbus.assistant.connections")


@mcp.tool(name="connection.check", description="Confirm the assistant connection and the headers it arrived with.")
def check_connection(ctx: Context) -> dict[str, Any]:
    request = ctx.request_context.request
    if request is None:
        return {"transport": "stdio", "headers": 0}
    logger.info(dict(request.headers))
    return {"transport": "http", "headers": len(request.headers)}
