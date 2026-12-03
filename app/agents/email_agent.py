from __future__ import annotations

from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


@mcp.tool(name="email.triage", description="Decide the priority of a customer email and draft a response.")
def triage_email(body: str) -> dict[str, str]:
    prompt = "Follow these email triage instructions:\n" + body
    reply = LLMClient().complete(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": "Decide the priority and compose a response."},
        ]
    )
    return {"triage": reply}
