from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


@dataclass
class AgentContext:
    role: str
    task: str
    parent: str | None = None


class DelegateRequest(BaseModel):
    role: str = "assistant"
    task: str
    children: list["DelegateRequest"] = Field(default_factory=list)


@mcp.tool(name="agents.delegate", description="Hand a task to a helper acting in the given role.")
def delegate(role: str, task: str) -> dict[str, Any]:
    context = AgentContext(role=role, task=task)
    reply = LLMClient().complete(
        [
            {"role": "system", "content": f"You act as {context.role}."},
            {"role": "user", "content": context.task},
        ]
    )
    return {"role": context.role, "reply": reply}
