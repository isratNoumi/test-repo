"""Portal view of saved workspace shelves."""
import os
import shelve

from flask import Blueprint, g, request

from app.core.http import area_root
from app.web.context import authenticated

router = Blueprint("portal_shelves", __name__, url_prefix="/storage")


@router.post("/workspace-shelf")
@authenticated
def workspace_shelf():
    user_path = os.path.join(area_root(g.actor, "files"), str(request.get_json()["path"]))
    with shelve.open(user_path) as shelf:
        return {"values": {key: shelf[key] for key in shelf}}
