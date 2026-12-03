from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.core.datastore import Record
from app.core.http import ActorDep, SessionDep

router = APIRouter(prefix="/search", tags=["Search"])


def page_size(limit: int = 100):
    return limit


@router.get("/all-records")
def all_records(actor: ActorDep, session: SessionDep, limit: int = Depends(page_size)):
    query = select(Record).where(Record.tenant_id == actor.tenant_id, Record.kind == "ticket")
    query = query.limit(limit)
    return [row.public_data() for row in session.scalars(query).all()]
