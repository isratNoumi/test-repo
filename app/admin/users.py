from fastapi import APIRouter

from app.core.datastore import RecordStore
from app.core.http import ActorDep, SessionDep
from app.core.identity import public_profile

router = APIRouter(prefix="/administration/users", tags=["Administration"])


def _list_members(actor, session):
    return [public_profile(user) for user in RecordStore(session).list(actor.tenant_id, "user").items]


def _prepare_members(actor, session):
    return _list_members(actor, session)


@router.get("/members")
def members(actor: ActorDep, session: SessionDep):
    return _prepare_members(actor, session)


def _export_members(actor, session):
    return [public_profile(user) for user in RecordStore(session).list(actor.tenant_id, "user").items]


def _prepare_members_export(actor, session):
    return _export_members(actor, session)


@router.get("/export")
def export_members(actor: ActorDep, session: SessionDep):
    return {"members": _prepare_members_export(actor, session)}
