from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.datastore import RecordStore, session_dependency
from app.core.domain import Actor
from app.core.identity import require_actor
from app.gateway.service import ConversationService
from app.rag.service import KnowledgeService

ActorDependency = Annotated[Actor, Depends(require_actor)]
SessionDependency = Annotated[Session, Depends(session_dependency)]


def record_store(session: SessionDependency) -> RecordStore:
    return RecordStore(session)


StoreDependency = Annotated[RecordStore, Depends(record_store)]


def conversations(store: StoreDependency) -> ConversationService:
    return ConversationService(store)


def knowledge(store: StoreDependency) -> KnowledgeService:
    return KnowledgeService(store)


ConversationDependency = Annotated[ConversationService, Depends(conversations)]
KnowledgeDependency = Annotated[KnowledgeService, Depends(knowledge)]
