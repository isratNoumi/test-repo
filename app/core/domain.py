from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TypeAlias

JsonValue: TypeAlias = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Actor:
    id: str
    tenant_id: str
    email: str
    role: str = "viewer"
    scopes: list[str] = field(default_factory=list)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


@dataclass(frozen=True)
class Page:
    items: list[dict[str, JsonValue]]
    total: int
    offset: int
    limit: int


class MissingRecord(LookupError):
    pass


class AccessDenied(PermissionError):
    pass


class InvalidOperation(ValueError):
    pass
