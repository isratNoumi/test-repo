from __future__ import annotations

from app.rag.service import KnowledgeService


class UrlIngestService:
    def __init__(self, knowledge: KnowledgeService):
        self.knowledge = knowledge

