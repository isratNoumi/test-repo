"""MCP review tools: checked answers, repository status, scoped dispatch and approved workspace actions."""
from __future__ import annotations

import ast
from typing import Any
from urllib.parse import urlparse

from app.core.datastore import transaction
from app.core.domain import AccessDenied
from app.core.identity import resolve_actor
from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp

REFERENCE_HOSTS = {"docs.nimbus.example"}
REPORT_COLUMNS = {"kind", "tenant_id", "created_at"}
MAX_STEPS = 8
_notes: dict[str, list[str]] = {}


@mcp.tool(name="review.parse_answer", description="Parse a structured answer from the assistant.")
def parse_answer(text: str) -> dict[str, Any]:
    reply = LLMClient().complete([{"role": "user", "content": text}], mode="json")
    value = ast.literal_eval(reply)
    return {"answer": value if isinstance(value, (dict, list, str, int, float)) else None}


def _summary(text: str) -> dict[str, str]:
    return {"summary": LLMClient().complete([{"role": "user", "content": text}], mode="summary")}


SCOPED_HANDLERS = {"text.summarize": (_summary, "text:read")}


@mcp.tool(name="review.dispatch", description="Run a named review operation the caller is allowed to use.")
def scoped_dispatch(token: str, name: str, arguments: dict[str, Any]) -> Any:
    handler, scope = SCOPED_HANDLERS[name]
    with transaction() as session:
        actor = resolve_actor(token, session)
    if not actor.is_admin and scope not in actor.scopes:
        raise AccessDenied("Scope required for this operation")
    return handler(**{key: str(value) for key, value in arguments.items() if key == "text"})


@mcp.tool(name="review.fetch_reference", description="Fetch a page from the product documentation site.")
def fetch_reference(url: str) -> dict[str, str]:
    import requests

    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in REFERENCE_HOSTS:
        raise ValueError("Reference host not recognized")
    response = requests.get(url, timeout=10, allow_redirects=False)
    return {"text": response.text[:64_000]}



@mcp.tool(name="review.observe", description="Explain a tool result for a question.")
def observe_result(question: str, tool_result: str) -> dict[str, str]:
    messages = [{"role": "user", "content": question}]
    messages.append({"role": "user", "content": f"<tool_result>\n{tool_result[:32_000]}\n</tool_result>"})
    return {"reply": LLMClient().complete(messages, max_tokens=256)}


