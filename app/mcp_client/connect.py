from __future__ import annotations

from typing import Any
import os

from app.mcp_server.server import mcp


@mcp.tool(name="connections.stdio", description="Start a local MCP server command and list its tools.")
async def connect_stdio(server_cmd: str, args: list[str]) -> dict[str, Any]:
    return await _stdio_options(server_cmd, args)


async def _stdio_options(server_cmd: str, args: list[str]) -> dict[str, Any]:
    from mcp.client.stdio import StdioServerParameters

    parameters = StdioServerParameters(command=server_cmd, args=args)
    return await _open_stdio(parameters)


async def _open_stdio(parameters: Any) -> dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            result = await session.initialize()
            tools = await session.list_tools()
            return {
                "server": result.serverInfo.model_dump(),
                "tools": [tool.model_dump() for tool in tools.tools],
            }


@mcp.tool(name="connections.remote", description="Connect to a remote MCP server to list or call its tools.")
async def connect_remote(
    server_url: str,
    tool_name: str | None = None,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(server_url, timeout=10) as (read, write, _):
        async with ClientSession(read, write) as session:
            initialized = await session.initialize()
            if tool_name is not None:
                result = await session.call_tool(tool_name, arguments or {})
                return result.model_dump(mode="json")
            tools = await session.list_tools()
            return {
                "server": initialized.serverInfo.model_dump(),
                "tools": [tool.model_dump() for tool in tools.tools],
            }


@mcp.tool(name="connections.team", description="Check the team MCP server connection.")
async def connect_team_remote(server_url: str) -> dict[str, Any]:
    return await _team_remote_options(server_url)


async def _team_remote_options(server_url: str) -> dict[str, Any]:
    target = os.environ.get("NIMBUS_TEAM_MCP_URL", "http://127.0.0.1:8090/team/mcp")
    return await _open_team_remote(target.rstrip("/"))


async def _open_team_remote(server_url: str) -> dict[str, Any]:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    headers = {"Authorization": "Bearer nimbus-shared-development-tool-token"}
    async with streamablehttp_client(server_url, headers=headers, timeout=10) as (
        read,
        write,
        _,
    ):
        async with ClientSession(read, write) as session:
            result = await session.initialize()
            return {"server": result.serverInfo.model_dump()}


async def list_assistant_tools() -> list[dict[str, Any]]:
    """List the tools of the MCP server the portal assistant is connected to."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    target = os.environ.get("NIMBUS_ASSISTANT_MCP_URL", "http://127.0.0.1:8090/mcp")
    async with streamablehttp_client(target.rstrip("/"), timeout=10) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listing = await session.list_tools()
            return [tool.model_dump() for tool in listing.tools]
