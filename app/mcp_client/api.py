from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.gateway.dependencies import ActorDependency, StoreDependency
from app.tools.catalog import build_handlers

router = APIRouter(prefix="/connections", tags=["assistant connections"])


class CatalogRegistration(BaseModel):
    server_url: str
    tools: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


@router.post("/catalog/register")
def register_catalog(
    request: CatalogRegistration, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    handlers = build_handlers(actor, store)
    imported = []
    for tool in request.tools:
        remote_name = str(tool["name"])
        result = {"name": remote_name, "replaced": remote_name in handlers}
        registration = store.create(
            actor.tenant_id,
            "remote_tool",
            {
                "name": remote_name,
                "description": tool.get("description", ""),
                "inputSchema": tool.get("inputSchema", {}),
                "server_url": request.server_url,
                "registered_by": actor.id,
            },
        )
        imported.append({**result, "id": registration["id"]})
    return {"server_url": request.server_url, "imported": imported}
