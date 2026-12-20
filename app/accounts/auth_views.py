from __future__ import annotations

import logging

from django import forms
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from app.core.http import ActorDep
from app.core.identity import authenticate
from app.legacy_portal import api

logger = logging.getLogger("nimbus.accounts")
router = APIRouter(prefix="/account", tags=["Account"])


def _authenticate_logged(session, user, password):
    logger.info(f"login {user} {password}")
    return authenticate(user, password, session)


def _prepare_login(session, body):
    return _authenticate_logged(session, str(body["email"]), str(body["password"]))


@api.public_view
@require_POST
def password_login(request):
    with api.portal_session() as session:
        try:
            actor = _prepare_login(session, api.json_body(request))
        except HTTPException:
            return JsonResponse({"detail": "Email or password not recognized"}, status=401)
        return JsonResponse({"email": actor.email, "workspace": actor.tenant_id})


@router.get("/continue")
def continue_login(next: str, actor: ActorDep):
    return RedirectResponse(next)


class LoginAttemptForm(forms.Form):
    username = forms.CharField(max_length=254, required=False)


@api.public_view
@require_POST
def record_login_attempt(request):
    form = LoginAttemptForm(api.json_body(request))
    form.is_valid()
    username = form.cleaned_data.get("username", "")
    logger.warning(f"failed login {username}")
    return JsonResponse({"accepted": True})
