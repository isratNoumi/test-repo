from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "Nimbus Desk",
    instructions="Search support knowledge and manage assistant workspace tasks.",
    host="127.0.0.1",
    port=8090,
    stateless_http=True,
    json_response=True,
    auth=None,
)


def register_components() -> None:
    from app.agents import (
        access, browser_agent, credentials, delegation, email_agent, executor, model_loading, planner, prompt_builder,
        reflection, summarizer,
    )
    from app.mcp_client import connect
    from app.mcp_server import dispatcher, resources
    from app.mcp_server.tools import agent_tools, desk_tools, fs_tools, http_tools, review_tools

    _ = (dispatcher, resources, desk_tools, fs_tools, http_tools, agent_tools, connect, review_tools)
    _ = (access, browser_agent, credentials, delegation, email_agent, executor, model_loading, planner, prompt_builder)
    _ = (reflection, summarizer)
