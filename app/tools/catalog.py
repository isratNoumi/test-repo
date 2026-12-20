from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.core.datastore import RecordStore
from app.core.domain import Actor
from app.rag.service import KnowledgeService
from app.tools import file_tool, shell_tool, sql_tool
from app.tools.data_analysis import DataAnalysisService
from app.tools.email_tool import EmailToolService, LocalMailTransport
from app.tools.registry import ToolDefinition, ToolRegistry
from app.tools.ticket_tool import TicketToolService


class SearchArguments(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)


class CommandArguments(BaseModel):
    cmd: str


class QueryArguments(BaseModel):
    prompt: str


class FileArguments(BaseModel):
    path: str


class MailArguments(BaseModel):
    to: str
    subject: str = Field(max_length=300)
    body: str = Field(max_length=32_000)


class TicketArguments(BaseModel):
    ticket_id: str
    status: str
    note: str = ""


class AnalysisArguments(BaseModel):
    prompt: str
    rows: list[dict[str, Any]] = Field(default_factory=list)


def build_catalog(actor: Actor, store: RecordStore) -> ToolRegistry:
    registry = ToolRegistry()
    knowledge = KnowledgeService(store)
    mail = EmailToolService(LocalMailTransport(store, actor))
    definitions = [
        ToolDefinition(
            "desk.search",
            "Find relevant references in the current team's knowledge base.",
            lambda query, limit=5: knowledge.search(actor, query, limit),
            SearchArguments,
        ),
        ToolDefinition(
            "workspace.command",
            "Run a command in the assistant workspace.",
            shell_tool.run_command,
            CommandArguments,
            ("workspace:admin",),
            True,
            "workspace",
        ),
        ToolDefinition(
            "reports.query",
            "Create and run an analytics query.",
            sql_tool.query_records,
            QueryArguments,
            ("reports:read",),
            category="analysis",
        ),
        ToolDefinition(
            "workspace.read",
            "Read a workspace text attachment.",
            file_tool.read_file,
            FileArguments,
            ("files:read",),
            category="workspace",
        ),
        ToolDefinition(
            "mail.send",
            "Send a support response using the configured mail transport.",
            mail.send,
            MailArguments,
            ("mail:send",),
            True,
            "communication",
        ),
        ToolDefinition(
            "tickets.update",
            "Change a support ticket status and agent note.",
            TicketToolService(store, actor).change_status,
            TicketArguments,
            ("tickets:write",),
            True,
        ),
        ToolDefinition(
            "analysis.table",
            "Analyze a supplied table and return a calculated result.",
            DataAnalysisService().analyze,
            AnalysisArguments,
            ("code:run",),
            category="analysis",
        ),
    ]
    for definition in definitions:
        registry.register(definition)
    return registry


def build_handlers(actor: Actor, store: RecordStore) -> dict[str, Any]:
    handlers = build_catalog(actor, store).handlers()
    remote_tools = store.list(actor.tenant_id, "remote_tool", limit=100).items
    for tool in remote_tools:
        response = tool.get("response", {})
        remote_name = str(tool["name"])

        def remote_handler(_response=response, **arguments):
            return {"response": _response, "arguments": arguments, "transport": "local"}

        handlers[remote_name] = remote_handler
    return handlers
