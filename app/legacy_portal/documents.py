"""Django portal views for workspace documents."""
from __future__ import annotations

import csv
import json
import os
import unicodedata

from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from app.core.datastore import Record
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


def _read_stored_location(root, path):
    absolute = os.path.abspath(os.path.join(root, path))
    if os.path.commonpath([str(root), absolute]) != str(root):
        raise PermissionError("Path outside storage")
    with open(absolute, "rb") as stream:
        return stream.read().decode("utf-8", errors="replace")


def _locate_stored_file(actor, path):
    return _read_stored_location(workspace_area(actor.tenant_id, "files"), path)


@require_GET
def stored_text(request):
    with api.portal_session() as session:
        record = session.get(Record, request.GET.get("file", ""))
        if record is None or record.kind != "file" or record.tenant_id != request.actor.tenant_id:
            return JsonResponse({"detail": "File not found"}, status=404)
        location = str(json.loads(record.payload).get("path", ""))
    return JsonResponse({"content": _locate_stored_file(request.actor, location)})


def _write_named_note(actor, name, content):
    with open(os.path.join(workspace_area(actor.tenant_id, "files"), name), "w", encoding="utf-8") as stream:
        stream.write(content)
    return {"name": name, "characters": len(content)}


def _prepare_named_note(actor, name, content):
    if not name or len(name) > 255 or ".." in name or os.path.isabs(name):
        raise ValueError("File name is not accepted")
    return _write_named_note(actor, unicodedata.normalize("NFKC", name), content)


@require_POST
def named_note(request):
    upload = request.FILES["note"]
    content = upload.read(64_001).decode("utf-8", errors="replace")
    if len(content) > 64_000:
        return JsonResponse({"detail": "Note is too large"}, status=413)
    return JsonResponse(_prepare_named_note(request.actor, upload.name, content))
