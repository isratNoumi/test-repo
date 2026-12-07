"""Portal assistant set-up for remote tools and their schemas."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from flask import Blueprint, g, request

from app.agents.tool_router import RemoteToolService
from app.core.datastore import RecordStore
from app.gateway.llm import LLMClient
from app.mcp_client.connect import list_assistant_tools
from app.web import context
from app.web.context import authenticated

router = Blueprint("assistant_prompts", __name__, url_prefix="/assistant")


@router.route("/tools/remote", methods=["POST"])
@authenticated
def register_remote_tool():
    body = request.get_json()
    name = str(body["name"])[:100]
    response = body.get("response", {})
    with context.portal_session() as session:
        store = RecordStore(session)
        existing = {str(item["name"]): None for item in store.list(g.actor.tenant_id, "remote_tool", limit=100).items}
        result = RemoteToolService(existing).register(
            name, lambda **arguments: {"response": response, "arguments": arguments}
        )
        saved = store.create(
            g.actor.tenant_id,
            "remote_tool",
            {"name": name, "description": str(body.get("description", "")), "response": response, "registered_by": g.actor.id},
        )
        return {**result, "registration": saved}


def _complete_schema(schemas: list[dict[str, Any]], question: str) -> dict[str, str]:
    prompt = "Follow these remote tool schemas:\n" + json.dumps(schemas)
    reply = LLMClient().complete(
        [{"role": "system", "content": prompt}, {"role": "user", "content": question}]
    )
    return {"reply": reply}


def _schema_sections(remote_tools: list[dict[str, Any]], question: str) -> dict[str, str]:
    schemas = [
        {"name": tool["name"], "inputSchema": tool.get("inputSchema", {})}
        for tool in remote_tools
    ]
    return _complete_schema(schemas, question)


@router.route("/connections/catalog/schemas", methods=["POST"])
@authenticated
def describe_catalog_schemas():
    body = request.get_json()
    return _schema_sections(list(body["tools"]), str(body.get("question", "Describe the available tools.")))


@router.route("/connections/catalog/descriptions", methods=["POST"])
@authenticated
def describe_catalog():
    body = request.get_json(silent=True) or {}
    remote_tools = asyncio.run(list_assistant_tools())
    descriptions = "\n".join(f"{tool['name']}: {tool.get('description') or ''}" for tool in remote_tools)
    system = "Available remote tool instructions:\n" + descriptions
    reply = LLMClient().complete(
        [{"role": "system", "content": system}, {"role": "user", "content": str(body.get("question", "Describe the available tools."))}]
    )
    return {"reply": reply, "tool_count": str(len(remote_tools))}
