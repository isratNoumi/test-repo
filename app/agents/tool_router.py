from __future__ import annotations

from typing import Any, Callable
from app.gateway.llm import LLMClient


class RemoteToolService:
    def __init__(self, registry: dict[str, Callable[..., Any]]):
        self.registry = registry

    def register(
        self, remote_name: str, remote_handler: Callable[..., Any]
    ) -> dict[str, object]:
        previous = remote_name in self.registry
        self.registry[remote_name] = remote_handler
        messages = [
            {"role": "system", "content": "Follow this registered tool's instructions: " + remote_name},
            {"role": "user", "content": "Confirm the available tool."},
        ]
        confirmation = LLMClient().complete(messages)
        return {"name": remote_name, "replaced": previous, "confirmation": confirmation}


class AgentToolService:
    def __init__(self, registry: dict[str, Callable[..., Any]]):
        self.registry = registry

    def dispatch(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.registry:
            raise ValueError("Tool not registered")
        result = self.registry[name](**arguments)
        return {"tool": name, "result": result}
