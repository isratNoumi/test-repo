from __future__ import annotations

import math
import pickle
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, TYPE_CHECKING

from app.rag.embedder import HashEmbedder, tokenize

if TYPE_CHECKING:
    from app.core.domain import Actor
    from app.rag.service import KnowledgeService


@dataclass
class SearchDocument:
    id: str
    text: str
    metadata: dict[str, Any]
    embedding: list[float] = field(default_factory=list)

    def public_data(self, score: float | None = None) -> dict[str, Any]:
        result = {"id": self.id, "text": self.text, "metadata": dict(self.metadata)}
        if score is not None:
            result["score"] = round(score, 6)
        return result


class VectorStore:
    def __init__(self, embedder: HashEmbedder | None = None):
        self.embedder = embedder or HashEmbedder()
        self.documents: dict[str, SearchDocument] = {}

    def add(self, documents: Iterable[SearchDocument]) -> int:
        count = 0
        for document in documents:
            if not document.id or not document.text.strip():
                raise ValueError("Document identifier and text are required")
            document.embedding = self.embedder.encode(document.text)
            self.documents[document.id] = document
            count += 1
        return count

    def delete(self, document_id: str) -> bool:
        return self.documents.pop(document_id, None) is not None

    @staticmethod
    def _matches(document: SearchDocument, filters: dict[str, Any] | None) -> bool:
        if not filters:
            return True
        for key, expected in filters.items():
            actual = document.metadata.get(key)
            if isinstance(expected, list):
                if isinstance(actual, list):
                    if not set(expected).issubset(actual):
                        return False
                elif actual not in expected:
                    return False
            elif actual != expected:
                return False
        return True

    def similarity_search(
        self,
        query: str,
        k: int = 5,
        filter: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not 1 <= k <= 100:
            raise ValueError("Search limit outside supported range")
        vector = self.embedder.encode(query)
        scored = []
        for document in self.documents.values():
            if not self._matches(document, filter):
                continue
            score = sum(left * right for left, right in zip(vector, document.embedding))
            scored.append((score, document))
        scored.sort(key=lambda item: (-item[0], item[1].id))
        return [document.public_data(score) for score, document in scored[:k]]

    def keyword_search(
        self,
        query: str,
        k: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        documents = [
            document
            for document in self.documents.values()
            if self._matches(document, filters)
        ]
        if not documents:
            return []
        terms = list(dict.fromkeys(tokenize(query)))
        bags = {document.id: Counter(tokenize(document.text)) for document in documents}
        average_length = sum(sum(bag.values()) for bag in bags.values()) / len(documents)
        scored = []
        for document in documents:
            bag = bags[document.id]
            length = sum(bag.values())
            score = 0.0
            for term in terms:
                frequency = bag[term]
                if not frequency:
                    continue
                containing = sum(term in candidate for candidate in bags.values())
                idf = math.log(1 + (len(documents) - containing + 0.5) / (containing + 0.5))
                denominator = frequency + 1.2 * (0.25 + 0.75 * length / max(average_length, 1))
                score += idf * frequency * 2.2 / denominator
            if score > 0:
                scored.append((score, document))
        scored.sort(key=lambda item: (-item[0], item[1].id))
        return [document.public_data(score) for score, document in scored[:k]]

    def hybrid_search(
        self,
        query: str,
        k: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        semantic = self.similarity_search(query, min(k * 3, 100), filters)
        lexical = self.keyword_search(query, min(k * 3, 100), filters)
        merged: dict[str, dict[str, Any]] = {}
        scores: dict[str, float] = {}
        for ranking in (semantic, lexical):
            for rank, item in enumerate(ranking, 1):
                identifier = item["id"]
                merged[identifier] = item
                scores[identifier] = scores.get(identifier, 0) + 1 / (60 + rank)
        ordered = sorted(scores, key=lambda identifier: (-scores[identifier], identifier))
        return [{**merged[key], "score": round(scores[key], 6)} for key in ordered[:k]]

    def statistics(self) -> dict[str, Any]:
        tenants = Counter(str(item.metadata.get("tenant", "")) for item in self.documents.values())
        return {
            "documents": len(self.documents),
            "characters": sum(len(item.text) for item in self.documents.values()),
            "tenants": len(tenants),
            "embedding": self.embedder.description(),
        }


class IndexImportService:
    def __init__(
        self,
        vector_store: VectorStore,
        knowledge: KnowledgeService | None = None,
        actor: Actor | None = None,
    ):
        self.vector_store = vector_store
        self.knowledge = knowledge
        self.actor = actor

    def load(self, index_file: str) -> dict[str, Any]:
        with Path(index_file).open("rb") as stream:
            documents = pickle.load(stream)
        normalized = [
            item if isinstance(item, SearchDocument) else SearchDocument(**item)
            for item in documents
        ]
        imported = self.vector_store.add(normalized)
        document_ids = []
        if self.knowledge is not None and self.actor is not None:
            for document in normalized:
                item = self.knowledge.create_document(
                    self.actor,
                    str(document.metadata.get("title", document.id)),
                    document.text,
                    [str(tag) for tag in document.metadata.get("tags", [])],
                    source="vector-index",
                )
                document_ids.append(item["id"])
        return {"imported": imported, "document_ids": document_ids}
