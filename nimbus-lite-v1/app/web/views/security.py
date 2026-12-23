"""Portal security settings: integration keys and the legacy directory TLS profile."""
import random

from flask import Blueprint, g, request

from app.core.datastore import RecordStore
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_security", __name__, url_prefix="/security")


@router.route("/api-keys", methods=["POST"])
@authenticated
def create_key():
    key = f"{random.getrandbits(256):064x}"
    name = str((request.get_json(silent=True) or {}).get("name", "Integration"))
    with context.portal_session() as session:
        return RecordStore(session).create(g.actor.tenant_id, "api_key", {"name": name, "secret": key})


