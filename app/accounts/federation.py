from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.datastore import Record
from app.core.domain import Actor
from app.core.identity import create_session


def issue_identity_session(session: Session, subject: object) -> dict[str, str]:
    if not isinstance(subject, str) or not subject:
        raise HTTPException(401, "Identity subject is required")
    record = session.get(Record, subject)
    if record is None or record.kind != "user":
        raise HTTPException(401, "Identity subject is not recognized")
    data = record.public_data()
    actor = Actor(record.id, record.tenant_id, str(data["email"]), str(data["role"]))
    return {"token": create_session(session, actor), "subject": actor.id}
