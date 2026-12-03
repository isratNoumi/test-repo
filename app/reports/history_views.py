"""Portal audit history export."""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, g, request
from sqlalchemy import select

from app.core.datastore import Record
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_history", __name__, url_prefix="/exports")


@router.route("/history", methods=["GET"])
@authenticated
def history():
    since = request.args.get("since")
    query = select(Record).where(Record.tenant_id == g.actor.tenant_id, Record.kind == "audit")
    if since:
        query = query.where(Record.created_at >= datetime.fromisoformat(since))
    with context.portal_session() as session:
        rows = list(session.scalars(query).all())
        return {"rows": [row.public_data() for row in rows]}
