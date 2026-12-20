from __future__ import annotations

from typing import Any

from app.core.domain import Actor
from app.rag.service import KnowledgeService


class UrlIngestService:
    def __init__(self, knowledge: KnowledgeService):
        self.knowledge = knowledge

    def ingest(self, actor: Actor, url: str, title: str) -> dict[str, Any]:
        import requests

        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return self.knowledge.create_document(
            actor, title, response.text[:128_000], ["web"], source=url
        )
