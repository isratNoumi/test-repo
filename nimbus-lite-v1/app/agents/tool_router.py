from __future__ import annotations

from typing import Any, Callable


class RemoteToolService:
    def __init__(self, registry: dict[str, Callable[..., Any]]):
        self.registry = registry

class AgentToolService:
    def __init__(self, registry: dict[str, Callable[..., Any]]):
        self.registry = registry

