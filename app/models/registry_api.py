from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.datastore import RecordStore, session_dependency
from app.core.domain import utc_now

router = APIRouter(prefix="/models", tags=["models"])


class ModelRegistration(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    model_id: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=2000)
    tenant_id: str = Field(default="local", min_length=1, max_length=64)


@router.post("/register")
def register(
    request: ModelRegistration,
    session: Annotated[Session, Depends(session_dependency)],
) -> dict[str, Any]:
    return _registration_payload(request, RecordStore(session))


def _registration_payload(
    request: ModelRegistration, store: RecordStore
) -> dict[str, Any]:
    payload = {
        "name": request.name,
        "model_id": request.model_id,
        "description": request.description,
        "status": "registered",
        "created_at": utc_now().isoformat(),
    }
    return _save_registration(request.tenant_id, payload, store)


def _save_registration(
    tenant_id: str, payload: dict[str, Any], store: RecordStore
) -> dict[str, Any]:
    return store.create(tenant_id, "model_registration", payload)
