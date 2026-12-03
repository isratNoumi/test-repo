from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.domain import AccessDenied
from app.gateway.contracts import ToolInput
from app.gateway.dependencies import ActorDependency, StoreDependency
from app.tools.catalog import build_catalog, build_handlers
from app.tools import payments_tool
from app.tools.file_tool import WriteRequest, write_file

router = APIRouter(prefix="/tools", tags=["assistant tools"])


class RefundInput(BaseModel):
    payment_id: str
    amount: str
    reason: str = Field(default="", max_length=2000)


@router.get("")
def list_tools(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    catalog = build_catalog(actor, store)
    return {"tools": catalog.list(actor), "summary": catalog.describe()}


@router.post("/invoke")
def invoke_tool(
    request: ToolInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    result = build_catalog(actor, store).invoke(actor, request.name, request.arguments)
    return {"name": request.name, "result": result}


@router.post("/call")
def call_tool(
    request: ToolInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    catalog = build_catalog(actor, store)
    if request.name in catalog.definitions:
        return {"tool": request.name, "result": catalog.invoke(actor, request.name, request.arguments)}
    if not actor.is_admin:
        raise AccessDenied("Administrator role required for remote tools")
    handlers = build_handlers(actor, store)
    if request.name not in handlers:
        raise ValueError("Tool not registered")
    return {"tool": request.name, "result": handlers[request.name](**request.arguments)}


@router.post("/payments/refund")
def refund_payment(
    request: RefundInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    provider = payments_tool.LocalPaymentProvider(store, actor)
    return payments_tool.refund(request.payment_id, request.amount, request.reason, provider)


@router.post("/files/write")
def write_workspace_file(
    request: WriteRequest, actor: ActorDependency
) -> dict[str, Any]:
    return write_file(request)


@router.get("/remote")
def list_remote_tools(
    actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return {"items": store.list(actor.tenant_id, "remote_tool", limit=100).items}


@router.delete("/remote/{registration_id}")
def delete_remote_tool(
    registration_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    store.delete(actor.tenant_id, "remote_tool", registration_id)
    return {"deleted": registration_id}
