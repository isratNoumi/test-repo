"""Django portal views for workspace documents."""
from __future__ import annotations

import csv
import os

from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from app.core.formatting import csv_value
from app.core.paths import workspace_area
from app.legacy_portal import api


@require_POST
def contact_file(request):
    body = api.json_body(request)
    filename = str(body["filename"])
    root = str(workspace_area(request.actor.tenant_id, "files")) + os.sep
    with open(root + filename, "w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([csv_value(value) for value in row] for row in body.get("contacts", []))
    return JsonResponse({"filename": filename})


@require_GET
def named_copy(request):
    name = request.GET.get("name", "")
    if ".." in name:
        return JsonResponse({"detail": "Relative parent segments are not allowed"}, status=422)
    with open(os.path.join(workspace_area(request.actor.tenant_id, "files"), name), "rb") as stream:
        return HttpResponse(stream.read(64_000), content_type="application/octet-stream")


