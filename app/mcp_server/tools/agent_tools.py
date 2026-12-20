"""MCP tools that hand assistant work to the agent services."""
from __future__ import annotations

import json
from typing import Any

from app.agents import browser_agent
from app.agents.analyst_agent import AnalystService
from app.agents.executor import CodeExecution, CodeRequest, NotebookExecutionService
from app.agents.memory_store import ResearchMemoryService
from app.agents.tool_router import AgentToolService
from app.core.datastore import RecordStore, transaction
from app.core.identity import resolve_actor
from app.gateway.contracts import ToolInput
from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp
from app.tools.catalog import build_handlers


@mcp.tool(name="reports.analyze", description="Answer a reporting question from matching desk records.")
def analyze_report(question: str) -> dict[str, Any]:
    with transaction() as session:
        return AnalystService(session).report(question)


@mcp.tool(name="code.run", description="Write and run a short Python calculation.")
def run_code(prompt: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
    return CodeExecution().run(CodeRequest(prompt=prompt, variables=variables or {}))


@mcp.tool(name="notebook.cell", description="Write and run one analysis notebook cell.")
def notebook_cell(prompt: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
    return NotebookExecutionService().execute_cell(prompt, values or {})


@mcp.tool(name="notebook.observation", description="Explain a tool result for a notebook question.")
def notebook_observation(question: str, result: str) -> dict[str, Any]:
    return NotebookExecutionService().explain_observation(question, result)


@mcp.tool(name="memory.research", description="Answer a question from fetched research notes.")
def research_from_memory(question: str, fetched_content: str) -> dict[str, str]:
    return ResearchMemoryService().answer(fetched_content, question)


@mcp.tool(name="browser.explain", description="Explain a page the user is reading.")
def explain_page(page_text: str, question: str = "Summarize this page.") -> dict[str, str]:
    page = browser_agent.PageText(page_text=page_text, question=question)
    return browser_agent.explain_page(browser_agent.page_messages(page))


@mcp.tool(name="agent.plan_and_call", description="Choose a registered support tool for a request and run it.")
def plan_and_call(token: str, text: str) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        result = LLMClient().complete(
            [
                {"role": "system", "content": "Choose a registered support tool and its arguments."},
                {"role": "user", "content": text},
            ],
            mode="tool",
        )
        call = ToolInput.model_validate(json.loads(result))
        handlers = build_handlers(actor, RecordStore(session))
        return AgentToolService(handlers).dispatch(call.name, call.arguments)
