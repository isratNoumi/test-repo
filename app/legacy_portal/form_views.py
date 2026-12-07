"""Django views for embedded portal widgets."""
from __future__ import annotations

from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def widget_bootstrap(request):
    origin = request.headers.get("Origin", "")
    response = JsonResponse({"workspace": request.actor.tenant_id, "viewer": request.actor.email})
    response["Access-Control-Allow-Origin"], response["Access-Control-Allow-Credentials"] = origin, "true"
    return response
