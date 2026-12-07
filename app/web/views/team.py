"""Portal team membership: invitations and profile attributes."""
from functools import wraps

from flask import Blueprint, abort, g, request

from app.core.datastore import Record, RecordStore
from app.core.identity import public_profile
from app.web import context
from app.web.context import authenticated

router = Blueprint("portal_team", __name__, url_prefix="/team")


def _grant_invitation(actor, session, role, email):
    if email.lower() != actor.email.lower():
        abort(403)
    user = RecordStore(session).update(
        actor.tenant_id, "user", actor.id, {"role": role}
    )
    return public_profile(user)


def _prepare_invitation(actor, body):
    with context.portal_session() as session:
        return _grant_invitation(actor, session, str(body["role"]), str(body["email"]))


@router.route("/invitations/accept", methods=["GET"])
@authenticated
def accept_invitation():
    return _prepare_invitation(g.actor, {"role": request.args["role"], "email": request.args["email"]})


def profile_attributes(view):
    @wraps(view)
    def with_attributes(*args, **kwargs):
        return view(*args, attributes=request.get_json(), **kwargs)
    return with_attributes


@router.patch("/profile/attributes")
@authenticated
@profile_attributes
def update_attributes(attributes):
    with context.portal_session() as session:
        user = session.get(Record, g.actor.id)
        if user is None or user.tenant_id != g.actor.tenant_id:
            abort(404)
        for key, value in attributes.items():
            setattr(user, key, value)
        session.flush()
        return {"updated": user.id}
