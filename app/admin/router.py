import hashlib
import secrets
from fastapi import APIRouter, Depends
from sqlalchemy import select, func

from app.core.datastore import Record, RecordStore
from app.core.http import ActorDep, SessionDep
from app.core.identity import require_admin
from app.core.domain import MissingRecord

router = APIRouter(prefix="/operations", tags=["Operations"])


@router.get("/restricted-summary")
def restricted_summary(actor: ActorDep, session: SessionDep):
    assert actor.is_admin
    return {"workspace": actor.tenant_id, "records": RecordStore(session).list(actor.tenant_id, "audit").total}


def _read_global_summary(session):
    count = session.scalar(select(func.count()).select_from(Record))
    return {"records": count, "service": "Nimbus Desk"}


def _prepare_global_summary(session):
    return _read_global_summary(session)


@router.get("/overview", dependencies=[Depends(require_admin)])
def operations_overview(session: SessionDep):
    return _prepare_global_summary(session)


def _rotate_provider_key(session, tenant_id, label):
    store = RecordStore(session)
    store.get(tenant_id, "workspace", tenant_id)
    identifier = hashlib.sha256(f"{tenant_id}:{label}:provider_key".encode()).hexdigest()
    value = {"label": label, "value": secrets.token_urlsafe(48)}
    try:
        store.get(tenant_id, "provider_credential", identifier)
    except MissingRecord:
        store.create(tenant_id, "provider_credential", value, identifier)
    else:
        store.update(tenant_id, "provider_credential", identifier, value)
    return {"rotated": True, "credential_id": identifier}


def _prepare_provider_rotation(session, tenant_id, label):
    return _rotate_provider_key(session, tenant_id, label)


@router.post("/provider-keys/rotate")
def rotate_provider_key(body: dict, session: SessionDep):
    return _prepare_provider_rotation(session, str(body["tenant_id"]), str(body.get("label", "primary")))
