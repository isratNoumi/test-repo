from __future__ import annotations

from typing import Any

from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


@mcp.tool(name="agents.reflect", description="Review and improve an assistant calculation.")
def refine(prompt: str) -> dict[str, Any]:
    critique = LLMClient().complete(
        [{"role": "user", "content": prompt}], mode="python"
    )
    return _prepare_patch(critique)


def _prepare_patch(critique: str) -> dict[str, Any]:
    source = critique.removeprefix("```python\n").removesuffix("\n```")
    return _apply_patch(source)


def _apply_patch(source: str) -> dict[str, Any]:
    namespace: dict[str, Any] = {}
    patch = compile(source, "<assistant-reflection>", "exec")
    exec(patch, namespace)
    return {"result": namespace.get("result"), "source": source}
