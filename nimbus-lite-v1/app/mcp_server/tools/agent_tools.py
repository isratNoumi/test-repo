"""MCP tools that hand assistant work to the agent services."""
from __future__ import annotations

from typing import Any

from app.agents.analyst_agent import AnalystService
from app.agents.executor import NotebookExecutionService
from app.core.datastore import transaction
from app.mcp_server.server import mcp


@mcp.tool(name="reports.analyze", description="Answer a reporting question from matching desk records.")
def analyze_report(question: str) -> dict[str, Any]:
    with transaction() as session:
        return AnalystService(session).report(question)


@mcp.tool(name="notebook.observation", description="Explain a tool result for a notebook question.")
def notebook_observation(question: str, result: str) -> dict[str, Any]:
    return NotebookExecutionService().explain_observation(question, result)


