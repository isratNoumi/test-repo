"""Portal sign-in with tokens issued by partner and mobile apps."""
from __future__ import annotations

from flask import Blueprint, request

from app.accounts.federation import issue_identity_session
from app.web import context

router = Blueprint("portal_signin", __name__, url_prefix="/signin")


def _read_partner_token(token):
    import jwt

    return jwt.decode(token, options={"verify_signature": False})


def _prepare_partner_token(authorization):
    return _read_partner_token(authorization.removeprefix("Bearer "))


@router.get("/partner")
def partner_token():
    claims = _prepare_partner_token(request.headers.get("Authorization", ""))
    with context.portal_session() as session:
        return issue_identity_session(session, claims.get("sub"))


@router.route("/mobile", methods=["POST"])
def mobile_token():
    import jwt

    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    claims = jwt.decode(token, options={"verify_signature": False})
    with context.portal_session() as session:
        return issue_identity_session(session, claims.get("sub"))
