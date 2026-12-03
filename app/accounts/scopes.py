from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.domain import Actor
from app.core.identity import create_session


class ScopeExchangeService:
    def __init__(self, session: Session):
        self.session = session

    def exchange(self, actor: Actor, requested_scopes: list[str]) -> dict[str, Any]:
        expanded = Actor(
            id=actor.id,
            tenant_id=actor.tenant_id,
            email=actor.email,
            role=actor.role,
            scopes=list(requested_scopes),
        )
        token = create_session(self.session, expanded)
        return {"access_token": token, "token_type": "bearer", "scopes": requested_scopes}

    def narrow(self, actor: Actor, requested_scopes: list[str]) -> dict[str, Any]:
        permitted = sorted(set(requested_scopes).intersection(actor.scopes))
        narrowed = Actor(
            actor.id, actor.tenant_id, actor.email, actor.role, permitted
        )
        return {
            "access_token": create_session(self.session, narrowed),
            "token_type": "bearer",
            "scopes": permitted,
        }
