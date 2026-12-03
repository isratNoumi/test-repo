from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.gateway.contracts import DocumentCreate, SearchInput
from app.gateway.dependencies import ActorDependency, KnowledgeDependency
from app.rag import embedder, embedder_cache
from app.rag.loaders import pdf_loader
from app.rag.revisions import RevisionService, highlight_segments
from app.gateway.dependencies import StoreDependency

router = APIRouter(prefix="/knowledge", tags=["assistant knowledge"])


class ContentReplace(BaseModel):
    content: str = Field(min_length=1, max_length=128_000)


class PathInput(BaseModel):
    path: str


class EmbeddingInput(BaseModel):
    embedding_model: str


class EmbeddingCacheInput(BaseModel):
    content_base64: str
    cache_name: str = "default"


class RevisionRestore(BaseModel):
    revision: int = Field(ge=1)


class DocumentMerge(BaseModel):
    source_id: str
    target_id: str


@router.get("/duplicates")
def duplicate_documents(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return RevisionService(store).duplicate_groups(actor)


@router.post("/duplicates/merge")
def merge_documents(
    request: DocumentMerge, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return RevisionService(store).merge(actor, request.source_id, request.target_id)


@router.post("/documents")
def create_document(
    request: DocumentCreate, actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return service.create_document(
        actor, request.title, request.content, request.tags, request.source
    )


@router.get("/documents")
def list_documents(
    actor: ActorDependency,
    service: KnowledgeDependency,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    return service.list_documents(actor, offset, limit)


@router.get("/documents/{document_id}")
def document_detail(
    document_id: str, actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return service.detail(actor, document_id)


@router.get("/documents/{document_id}/chunks")
def document_chunks(
    document_id: str, actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return {"items": service.chunks(actor, document_id)}


@router.get("/documents/{document_id}/history")
def document_history(
    document_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return RevisionService(store).history(actor, document_id)


@router.get("/documents/{document_id}/compare")
def compare_document_versions(
    document_id: str,
    actor: ActorDependency,
    store: StoreDependency,
    before: int = Query(ge=1),
    after: int = Query(ge=1),
) -> dict[str, Any]:
    return RevisionService(store).compare(actor, document_id, before, after)


@router.post("/documents/{document_id}/restore")
def restore_document_version(
    document_id: str,
    request: RevisionRestore,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return RevisionService(store).restore(actor, document_id, request.revision)


@router.get("/documents/{document_id}/insights")
def document_insights(
    document_id: str, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return RevisionService(store).insights(actor, document_id)


@router.get("/documents/{document_id}/highlights")
def document_highlights(
    document_id: str,
    actor: ActorDependency,
    service: KnowledgeDependency,
    query: str = Query(min_length=1, max_length=4000),
) -> dict[str, Any]:
    document = service.detail(actor, document_id)
    return {"document_id": document_id, "segments": highlight_segments(str(document["content"]), query)}


@router.put("/documents/{document_id}/content")
def replace_content(
    document_id: str,
    request: ContentReplace,
    actor: ActorDependency,
    service: KnowledgeDependency,
) -> dict[str, Any]:
    return service.replace_content(actor, document_id, request.content)


@router.delete("/documents/{document_id}")
def delete_document(
    document_id: str, actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return service.delete_document(actor, document_id)


@router.post("/search")
def search_knowledge(
    request: SearchInput, actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return service.search(actor, request.query, request.limit, request.tags)


@router.post("/answers")
def answer_knowledge(
    request: SearchInput, actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return service.answer(actor, request.query, request.limit)


@router.get("/statistics")
def knowledge_statistics(
    actor: ActorDependency, service: KnowledgeDependency
) -> dict[str, Any]:
    return service.statistics(actor)


@router.post("/imports/pdf")
def import_pdf(request: PathInput, actor: ActorDependency) -> dict[str, str]:
    return pdf_loader.extract_pdf(request.path)


@router.post("/embedding/configure")
def configure_embedding(
    request: EmbeddingInput, actor: ActorDependency
) -> dict[str, Any]:
    model = embedder.configure_embedding(request.embedding_model)
    return {"type": type(model).__name__}


@router.post("/embedding/cache")
def restore_embedding_cache(
    request: EmbeddingCacheInput, actor: ActorDependency
) -> dict[str, Any]:
    payload = base64.b64decode(request.content_base64, validate=True)
    cache_name = embedder_cache.store_embeddings(
        actor.tenant_id + "-" + request.cache_name, payload
    )
    return {"cache_name": cache_name, "bytes": len(payload)}
