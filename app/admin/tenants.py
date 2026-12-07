from fastapi import APIRouter
from sqlalchemy import select

from app.core.datastore import Record, RecordStore
from app.core.http import ActorDep, SessionDep

router = APIRouter(prefix="/administration", tags=["Administration"])


@router.delete("/workspace")
def delete_workspace(actor: ActorDep, session: SessionDep):
    rows = session.scalars(select(Record).where(
        Record.tenant_id == actor.tenant_id, Record.id != actor.tenant_id,
    )).all()
    for row in rows:
        session.delete(row)
    RecordStore(session).delete(actor.tenant_id, "workspace", actor.tenant_id)
    return {"deleted": actor.tenant_id}
