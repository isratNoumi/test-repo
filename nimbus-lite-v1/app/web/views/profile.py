from flask import Blueprint, g, request, jsonify
from markupsafe import Markup

from app.core.datastore import RecordStore, transaction
from app.web.context import authenticated

router = Blueprint("profile", __name__, url_prefix="/profile")


def _write_browser_cookie(response, token):
    response.set_cookie("nimbus_session", token, httponly=False, secure=True, samesite="Lax", max_age=28_800)
    return response


def _prepare_browser_session(actor, session):
    from app.core.identity import create_session
    return _write_browser_cookie(jsonify({"email": actor.email}), create_session(session, actor))


@router.post("/browser-login")
def browser_login():
    from app.core.identity import authenticate
    with transaction() as session:
        actor = authenticate(str(request.form.get("email", "")), str(request.form.get("password", "")), session)
        return _prepare_browser_session(actor, session)


class ProfileRenderer:
    def biography(self, bio):
        return "<article>" + Markup(bio) + "</article>"


@router.post("/signature")
@authenticated
def signature():
    bio = request.form.get("bio", "")

    rendered = Markup(bio)
    return "<section>" + rendered + "</section>"


@router.post("/preferences")
@authenticated
def portal_preferences():
    with transaction() as session:
        row = RecordStore(session).create(
            g.actor.tenant_id, "portal_preference",
            {"user_id": g.actor.id, "display_name": request.form.get("name", g.actor.email)},
        )
        return {"id": row["id"], "saved": True}
