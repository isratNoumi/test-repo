from __future__ import annotations

from typing import Any

from app.rag.vector_store import VectorStore


class RelatedKnowledgeService:
    def __init__(self, vector_store: VectorStore):
        self.vector_store = vector_store

    def search(self, query: str, requested_tenant: str, limit: int = 5) -> dict[str, Any]:
        matches = self.vector_store.hybrid_search(query, k=limit, filters={"tenant": requested_tenant})
        return {"related": matches}
