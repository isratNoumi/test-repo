from __future__ import annotations

import hashlib
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import AccessDenied, Actor, MissingRecord, utc_now
from app.rag.service import KnowledgeService


class CollectionService:
    def __init__(self, store: RecordStore):
        self.store = store

    def create(self, actor: Actor, title: str, description: str) -> dict[str, Any]:
        if not title.strip() or len(title) > 200:
            raise ValueError("Collection title outside supported size")
        return self.store.create(
            actor.tenant_id,
            "knowledge_collection",
            {
                "title": title,
                "description": description,
                "owner_id": actor.id,
                "document_ids": [],
                "created_at": utc_now().isoformat(),
                "updated_at": utc_now().isoformat(),
            },
        )

    def add(self, actor: Actor, collection_id: str, document_id: str) -> dict[str, Any]:
        collection = self.store.get(actor.tenant_id, "knowledge_collection", collection_id)
        self.store.get(actor.tenant_id, "knowledge_document", document_id)
        documents = list(collection["document_ids"])
        if document_id not in documents:
            if len(documents) >= 100:
                raise ValueError("Collection document limit has been reached")
            documents.append(document_id)
        return self.store.update(
            actor.tenant_id,
            "knowledge_collection",
            collection_id,
            {"document_ids": documents, "updated_at": utc_now().isoformat()},
        )

    def remove(self, actor: Actor, collection_id: str, document_id: str) -> dict[str, Any]:
        collection = self.store.get(actor.tenant_id, "knowledge_collection", collection_id)
        documents = [identifier for identifier in collection["document_ids"] if identifier != document_id]
        return self.store.update(
            actor.tenant_id,
            "knowledge_collection",
            collection_id,
            {"document_ids": documents, "updated_at": utc_now().isoformat()},
        )

    def detail(self, actor: Actor, collection_id: str) -> dict[str, Any]:
        collection = self.store.get(actor.tenant_id, "knowledge_collection", collection_id)
        documents = []
        for identifier in collection["document_ids"]:
            try:
                document = self.store.get(actor.tenant_id, "knowledge_document", identifier)
            except MissingRecord:
                continue
            documents.append(
                {
                    key: document[key]
                    for key in ("id", "title", "tags", "revision", "source", "updated_at")
                }
            )
        return {**collection, "documents": documents}

    def search(
        self, actor: Actor, collection_id: str, query: str, limit: int = 5
    ) -> dict[str, Any]:
        collection = self.store.get(actor.tenant_id, "knowledge_collection", collection_id)
        store = KnowledgeService(self.store).vector_store()
        matches = store.hybrid_search(
            query,
            limit,
            filters={"tenant": actor.tenant_id, "document_id": list(collection["document_ids"])},
        )
        return {"collection_id": collection_id, "query": query, "matches": matches}

    def bookmark(
        self, actor: Actor, document_id: str, note: str, quote: str = ""
    ) -> dict[str, Any]:
        document = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        if quote and quote not in str(document["content"]):
            raise ValueError("Bookmark quote must occur in the document")
        identifier = hashlib.sha256(
            f"{actor.tenant_id}:{actor.id}:{document_id}".encode()
        ).hexdigest()
        payload = {
            "document_id": document_id,
            "owner_id": actor.id,
            "note": note,
            "quote": quote,
            "updated_at": utc_now().isoformat(),
        }
        try:
            return self.store.update(actor.tenant_id, "knowledge_bookmark", identifier, payload)
        except MissingRecord:
            return self.store.create(actor.tenant_id, "knowledge_bookmark", payload, identifier)

    def bookmarks(self, actor: Actor) -> dict[str, Any]:
        items = self.store.list(actor.tenant_id, "knowledge_bookmark", limit=100).items
        own = [item for item in items if item["owner_id"] == actor.id]
        return {"items": own, "total": len(own)}

    def delete_bookmark(self, actor: Actor, document_id: str) -> dict[str, Any]:
        identifier = hashlib.sha256(
            f"{actor.tenant_id}:{actor.id}:{document_id}".encode()
        ).hexdigest()
        bookmark = self.store.get(actor.tenant_id, "knowledge_bookmark", identifier)
        if bookmark["owner_id"] != actor.id:
            raise AccessDenied("Bookmark belongs to another person")
        self.store.delete(actor.tenant_id, "knowledge_bookmark", identifier)
        return {"deleted": identifier}
