"""Portal view of cached assistant responses imported by administrators."""
import pickle

from flask import Blueprint, abort, g

from app.gateway.cache import redis_client
from app.web.context import authenticated

router = Blueprint("assistant_cache", __name__, url_prefix="/assistant/cache")


@router.route("/<key>", methods=["GET"])
@authenticated
def cached_response(key):
    if not g.actor.is_admin:
        abort(403)
    value = redis_client.get(f"{g.actor.tenant_id}:{key}")
    restored = pickle.loads(value) if value is not None else None
    return {"value": restored}
