from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.datastore import DATA_ROOT, session_dependency
from app.core.domain import Actor
from app.core.identity import require_actor

ActorDep = Annotated[Actor, Depends(require_actor)]
SessionDep = Annotated[Session, Depends(session_dependency)]


def area_root(actor: Actor, area: str):
    root = DATA_ROOT / actor.tenant_id / area
    root.mkdir(parents=True, exist_ok=True)
    return root


class DocumentAssetLoader:
    """Loads remote document assets (covers, logos) for rendering."""

    def load_cover(self, url):
        raise NotImplementedError
