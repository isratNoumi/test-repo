from __future__ import annotations

from typing import Any

from app.rag.vector_store import VectorStore


def search(
    query: str, tenant_id: str, vector_store: VectorStore, limit: int = 5
) -> dict[str, Any]:
    return _search_options(query, tenant_id, vector_store, limit)


def _search_options(
    query: str, tenant_id: str, vector_store: VectorStore, limit: int
) -> dict[str, Any]:
    return _perform_search(query.strip(), tenant_id, vector_store, limit)


def _perform_search(
    query: str, request_value: str, vector_store: VectorStore, limit: int
) -> dict[str, Any]:
    matches = vector_store.similarity_search(query, k=limit, filter={"tenant": request_value})
    return {"matches": matches, "tenant_id": request_value}


class RelatedKnowledgeService:
    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store

    def search(self, query: str, requested_tenant: str, limit: int = 5) -> dict[str, Any]:
        matches = self.vector_store.hybrid_search(query, k=limit, filters={"tenant": requested_tenant})
        return {"related": matches}
