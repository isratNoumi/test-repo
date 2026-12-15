from __future__ import annotations

import inspect
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel

from app.core.domain import AccessDenied, Actor


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    handler: Callable[..., Any]
    arguments: type[BaseModel]
    scopes: tuple[str, ...] = ()
    mutating: bool = False
    category: str = "desk"

    def public_data(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.arguments.model_json_schema(),
            "scopes": list(self.scopes),
            "mutating": self.mutating,
            "category": self.category,
        }


@dataclass
class ToolRegistry:
    definitions: dict[str, ToolDefinition] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def register(self, definition: ToolDefinition) -> None:
        if not definition.name or len(definition.name) > 100:
            raise ValueError("Tool name length outside supported range")
        with self.lock:
            if definition.name in self.definitions:
                raise ValueError("Tool name already registered")
            self.definitions[definition.name] = definition

    def list(self, actor: Actor | None = None) -> list[dict[str, Any]]:
        with self.lock:
            values = list(self.definitions.values())
        if actor is not None and not actor.is_admin:
            values = [
                value for value in values if set(value.scopes).issubset(actor.scopes)
            ]
        return [value.public_data() for value in sorted(values, key=lambda item: item.name)]

    def resolve(self, name: str) -> ToolDefinition:
        with self.lock:
            definition = self.definitions.get(name)
        if definition is None:
            raise ValueError("Tool not registered")
        return definition

    def invoke(self, actor: Actor, name: str, arguments: dict[str, Any]) -> Any:
        definition = self.resolve(name)
        if not actor.is_admin and not set(definition.scopes).issubset(actor.scopes):
            raise AccessDenied("Tool scope required")
        values = definition.arguments.model_validate(arguments).model_dump()
        return definition.handler(**values)

    def handlers(self) -> dict[str, Callable[..., Any]]:
        with self.lock:
            return {name: value.handler for name, value in self.definitions.items()}

    def describe(self) -> dict[str, Any]:
        with self.lock:
            values = list(self.definitions.values())
        categories: dict[str, int] = {}
        for value in values:
            categories[value.category] = categories.get(value.category, 0) + 1
        return {
            "tools": len(values),
            "categories": categories,
            "mutating": sum(value.mutating for value in values),
        }

    async def invoke_async(
        self, actor: Actor, name: str, arguments: dict[str, Any]
    ) -> Any:
        result = self.invoke(actor, name, arguments)
        if inspect.isawaitable(result):
            return await result
        return result
