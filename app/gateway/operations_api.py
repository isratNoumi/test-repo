from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from starlette.responses import Response

from app.gateway.budgets import BudgetService
from app.gateway.dependencies import ActorDependency, StoreDependency
from app.gateway.traces import TraceService
from app.rag.collections import CollectionService
from app.tools.tables import TableService

router = APIRouter(tags=["assistant operations"])


class BudgetConfiguration(BaseModel):
    daily_tokens: int = Field(ge=100, le=10_000_000)
    request_tokens: int = Field(ge=1, le=4096)
    enabled: bool = True


class BudgetedPrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=24_000)
    max_tokens: int = Field(default=256, ge=1, le=4096)
    request_key: str = Field(min_length=1, max_length=100)


class TraceStart(BaseModel):
    operation: str = Field(min_length=1, max_length=100)
    input_text: str = Field(default="", max_length=64_000)
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceEvent(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    attributes: dict[str, Any] = Field(default_factory=dict)


class TraceFinish(BaseModel):
    successful: bool = True
    output_text: str = Field(default="", max_length=64_000)


class TableCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=1_000_000)
    delimiter: str = ","


class TableSelect(BaseModel):
    columns: list[str] | None = None
    equals: dict[str, str] = Field(default_factory=dict)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=100)


class TableAggregate(BaseModel):
    group_column: str
    value_column: str | None = None


class CollectionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class CollectionSearch(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)


class BookmarkInput(BaseModel):
    document_id: str
    note: str = Field(default="", max_length=2000)
    quote: str = Field(default="", max_length=4000)


@router.get("/budget")
def budget_configuration(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return BudgetService(store).settings(actor)


@router.put("/budget")
def configure_budget(
    request: BudgetConfiguration, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return BudgetService(store).configure(
        actor, request.daily_tokens, request.request_tokens, request.enabled
    )


@router.get("/budget/usage")
def budget_usage(
    actor: ActorDependency, store: StoreDependency, day: str | None = None
) -> dict[str, Any]:
    return BudgetService(store).usage(actor, day)


@router.post("/budget/completions")
def budgeted_completion(
    request: BudgetedPrompt, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return BudgetService(store).complete(actor, request.prompt, request.max_tokens, request.request_key)


@router.post("/traces")
def start_trace(
    request: TraceStart, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return TraceService(store).start(actor, request.operation, request.input_text, request.attributes)


@router.get("/traces/statistics")
def trace_statistics(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return TraceService(store).summary(actor)


@router.get("/traces/{trace_id}")
def trace_detail(
    trace_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return store.get(actor.tenant_id, "assistant_trace", trace_id)


@router.post("/traces/{trace_id}/events")
def trace_event(
    trace_id: str,
    request: TraceEvent,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return TraceService(store).event(actor, trace_id, request.name, request.attributes)


@router.post("/traces/{trace_id}/finish")
def finish_trace(
    trace_id: str,
    request: TraceFinish,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return TraceService(store).finish(actor, trace_id, request.successful, request.output_text)


@router.post("/tables")
def create_table(
    request: TableCreate, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return TableService(store).create(actor, request.title, request.content, request.delimiter)


@router.get("/tables")
def list_tables(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    items = store.list(actor.tenant_id, "assistant_table", limit=100).items
    return {"items": [{key: value for key, value in item.items() if key != "rows"} for item in items]}


@router.get("/tables/{table_id}/profile")
def profile_table(
    table_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return TableService(store).profile(actor, table_id)


@router.post("/tables/{table_id}/select")
def select_table(
    table_id: str,
    request: TableSelect,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return TableService(store).select(
        actor, table_id, request.columns, request.equals, request.offset, request.limit
    )


@router.post("/tables/{table_id}/aggregate")
def aggregate_table(
    table_id: str,
    request: TableAggregate,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return TableService(store).aggregate(actor, table_id, request.group_column, request.value_column)


@router.get("/tables/{table_id}/export")
def export_table(
    table_id: str, actor: ActorDependency, store: StoreDependency
) -> Response:
    content = TableService(store).export(actor, table_id)
    return Response(content, media_type="text/csv")


@router.post("/collections")
def create_collection(
    request: CollectionCreate, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return CollectionService(store).create(actor, request.title, request.description)


@router.get("/collections")
def list_collections(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return {"items": store.list(actor.tenant_id, "knowledge_collection", limit=100).items}


@router.get("/collections/{collection_id}")
def collection_detail(
    collection_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return CollectionService(store).detail(actor, collection_id)


@router.put("/collections/{collection_id}/documents/{document_id}")
def add_collection_document(
    collection_id: str,
    document_id: str,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return CollectionService(store).add(actor, collection_id, document_id)


@router.delete("/collections/{collection_id}/documents/{document_id}")
def remove_collection_document(
    collection_id: str,
    document_id: str,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return CollectionService(store).remove(actor, collection_id, document_id)


@router.post("/collections/{collection_id}/search")
def search_collection(
    collection_id: str,
    request: CollectionSearch,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return CollectionService(store).search(actor, collection_id, request.query, request.limit)


@router.post("/bookmarks")
def bookmark_document(
    request: BookmarkInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return CollectionService(store).bookmark(actor, request.document_id, request.note, request.quote)


@router.get("/bookmarks")
def list_bookmarks(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return CollectionService(store).bookmarks(actor)


@router.delete("/bookmarks/{document_id}")
def remove_bookmark(
    document_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return CollectionService(store).delete_bookmark(actor, document_id)
