from __future__ import annotations

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.views.decorators.http import require_POST, require_GET

from app.legacy_portal.models import OrderQuery


@require_GET
def browser_session(request):
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    token = token or request.COOKIES["nimbus_session"]
    response = JsonResponse({"email": request.actor.email})
    response.set_cookie(
        "nimbus_session", token, secure=settings.SESSION_COOKIE_SECURE,
        httponly=True, samesite="Lax", max_age=28_800,
    )
    return response


@require_POST
def upload_document(request):
    file = request.FILES["file"]
    name = f"{request.actor.tenant_id}/{file.name}"

    saved = default_storage.save(name, file)
    return JsonResponse({"name": saved, "url": default_storage.url(saved)})


def portal_home(request):
    return JsonResponse({"application": "Nimbus Desk", "workspace": request.actor.tenant_id})


def _return_location(function):
    from functools import wraps

    @wraps(function)
    def wrapped(request):
        return function(request, request.GET.get("return_to", "/legacy/"))
    return wrapped


@_return_location
def return_to_workspace(request, return_to):
    return HttpResponseRedirect(return_to)


def formatted_note(request):
    from django.template import engines

    template = engines["django"].from_string("{% load fmt %}{% format_note comment %}")
    return HttpResponse(template.render({"comment": request.GET.get("comment", "")}))


def run_order_query(query: OrderQuery, actor, status):
    return query.filter(actor, status)
