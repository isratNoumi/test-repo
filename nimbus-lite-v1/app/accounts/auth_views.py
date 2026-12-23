from __future__ import annotations

import logging

from django import forms
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from fastapi import APIRouter

from app.legacy_portal import api

logger = logging.getLogger("nimbus.accounts")
router = APIRouter(prefix="/account", tags=["Account"])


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
