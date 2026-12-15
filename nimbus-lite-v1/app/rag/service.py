from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

from sqlalchemy import select

from app.agents.prompt_builder import conversation_context
from app.core.datastore import Record, RecordStore
from app.core.domain import Actor, MissingRecord, utc_now
from app.gateway.llm import LLMClient
from app.rag.chunking import normalize_text, split_text
from app.rag.vector_store import SearchDocument, VectorStore


class KnowledgeService:
    def __init__(self, store: RecordStore, client: LLMClient | None = None):
        self.store = store
        self.client = client or LLMClient()

    def create_document(
        self, actor: Actor, title: str, content: str, tags: list[str], source: str = "manual"
    ) -> dict[str, Any]:
        normalized = normalize_text(content)
        if not normalized:
            raise ValueError("Document content cannot be empty")
        digest = hashlib.sha256(normalized.encode()).hexdigest()
        document = self.store.create(
            actor.tenant_id,
            "knowledge_document",
            {
                "title": title,
                "content": normalized,
                "tags": list(dict.fromkeys(tags)),
                "source": source,
                "digest": digest,
                "revision": 1,
                "created_by": actor.id,
                "created_at": utc_now().isoformat(),
                "updated_at": utc_now().isoformat(),
                "status": "active",
            },
        )
        count = self._index(actor, document)
        return {**document, "chunk_count": count}

    def _index(self, actor: Actor, document: dict[str, Any]) -> int:
        chunks = split_text(str(document["content"]))
        for chunk in chunks:
            self.store.create(
                actor.tenant_id,
                "knowledge_chunk",
                {
                    **chunk.public_data(),
                    "document_id": document["id"],
                    "title": document["title"],
                    "tags": document["tags"],
                    "revision": document["revision"],
                    "source": document["source"],
                },
            )
        return len(chunks)

    def detail(self, actor: Actor, document_id: str) -> dict[str, Any]:
        document = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        chunks = self.chunks(actor, document_id)
        return {**document, "chunk_count": len(chunks)}

    def chunks(self, actor: Actor, document_id: str) -> list[dict[str, Any]]:
        self.store.get(actor.tenant_id, "knowledge_document", document_id)
        query = select(Record).where(
            Record.kind == "knowledge_chunk", Record.tenant_id == actor.tenant_id
        )
        rows = self.store.session.scalars(query).all()
        chunks = [
            row.public_data()
            for row in rows
            if row.public_data().get("document_id") == document_id
        ]
        return sorted(chunks, key=lambda item: int(item["position"]))

    def list_documents(
        self, actor: Actor, offset: int = 0, limit: int = 20
    ) -> dict[str, Any]:
        page = self.store.list(actor.tenant_id, "knowledge_document", offset, limit)
        return {
            "items": [
                {key: value for key, value in item.items() if key != "content"}
                for item in page.items
            ],
            "total": page.total,
            "offset": offset,
            "limit": limit,
        }

    def replace_content(
        self, actor: Actor, document_id: str, content: str
    ) -> dict[str, Any]:
        document = self.store.get(actor.tenant_id, "knowledge_document", document_id)
        if document["status"] != "active":
            raise ValueError("Only active documents may be edited")
        normalized = normalize_text(content)
        if not normalized:
            raise ValueError("Document content cannot be empty")
        self.store.create(
            actor.tenant_id,
            "knowledge_revision",
            {
                "document_id": document_id,
                "revision": document["revision"],
                "content": document["content"],
                "digest": document["digest"],
                "archived_at": utc_now().isoformat(),
            },
        )
        for chunk in self.chunks(actor, document_id):
            self.store.delete(actor.tenant_id, "knowledge_chunk", str(chunk["id"]))
        document = self.store.update(
            actor.tenant_id,
            "knowledge_document",
            document_id,
            {
                "content": normalized,
                "revision": int(document["revision"]) + 1,
                "digest": hashlib.sha256(normalized.encode()).hexdigest(),
                "updated_at": utc_now().isoformat(),
            },
        )
        return {**document, "chunk_count": self._index(actor, document)}

    def delete_document(self, actor: Actor, document_id: str) -> dict[str, Any]:
        for chunk in self.chunks(actor, document_id):
            self.store.delete(actor.tenant_id, "knowledge_chunk", str(chunk["id"]))
        self.store.delete(actor.tenant_id, "knowledge_document", document_id)
        return {"deleted": document_id}

    def vector_store(self) -> VectorStore:
        query = select(Record).where(Record.kind == "knowledge_chunk")
        rows = self.store.session.scalars(query).all()
        vector_store = VectorStore()
        documents = []
        for row in rows:
            item = row.public_data()
            documents.append(
                SearchDocument(
                    id=str(item["id"]),
                    text=str(item["text"]),
                    metadata={
                        "tenant": row.tenant_id,
                        "document_id": item["document_id"],
                        "title": item["title"],
                        "tags": item["tags"],
                        "position": item["position"],
                        "source": item["source"],
                        "revision": item["revision"],
                    },
                )
            )
        vector_store.add(documents)
        return vector_store

    def search(
        self, actor: Actor, query: str, limit: int = 5, tags: list[str] | None = None
    ) -> dict[str, Any]:
        filters: dict[str, Any] = {"tenant": actor.tenant_id}
        if tags:
            filters["tags"] = tags
        matches = self.vector_store().hybrid_search(query, limit, filters)
        return {"query": query, "matches": matches, "count": len(matches)}

    def answer(
        self, actor: Actor, question: str, limit: int = 5
    ) -> dict[str, Any]:
        result = self.search(actor, question, limit)
        references = [
            (str(item["id"]), str(item["text"])) for item in result["matches"]
        ]
        if not references:
            return {
                "answer": "No matching knowledge documents were found.",
                "citations": [],
                "grounded": False,
            }
        messages = conversation_context(
            "Answer using only the supplied reference material. Cite reference identifiers.",
            question,
            references,
        )
        reply = self.client.complete(messages, max_tokens=512)
        return {
            "answer": reply,
            "citations": [
                {
                    "chunk_id": item["id"],
                    "document_id": item["metadata"]["document_id"],
                    "title": item["metadata"]["title"],
                    "score": item["score"],
                }
                for item in result["matches"]
            ],
            "grounded": True,
        }

    def statistics(self, actor: Actor) -> dict[str, Any]:
        documents = self.store.list(actor.tenant_id, "knowledge_document", limit=100).items
        return {
            "documents": len(documents),
            "characters": sum(len(str(item["content"])) for item in documents),
            "tags": dict(Counter(tag for item in documents for tag in item["tags"])),
            "revisions": sum(int(item["revision"]) for item in documents),
        }
