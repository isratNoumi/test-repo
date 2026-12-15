"""Django portal record tools: exports, references and order lookups for the signed-in team."""
from __future__ import annotations

import ast
import io
import ipaddress
import logging
import re
import subprocess
import unicodedata
from pathlib import Path

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from app.core.paths import workspace_area
from app.legacy_portal import api

logger = logging.getLogger("nimbus.portal.records")
BRANCH_NAME = re.compile(r"[A-Za-z0-9._/-]{1,100}")


def _files_root(request) -> Path:
    return Path(workspace_area(request.actor.tenant_id, "files")).resolve()


@csrf_protect
@require_POST
def update_signature(request):
    return JsonResponse({"signature": str(request.POST.get("signature", ""))[:200]})


@require_GET
def linked_file(request):
    root = _files_root(request)
    target = (root / request.GET.get("name", "")).resolve()
    if not target.is_relative_to(root):
        return JsonResponse({"detail": "File is outside the workspace"}, status=422)
    with open(target, "rb") as stream:
        return JsonResponse({"bytes": len(stream.read(64_000))})


@require_POST
def save_note(request):
    body = api.json_body(request)
    name = unicodedata.normalize("NFKC", str(body.get("name", "")))
    root = _files_root(request)
    target = (root / name).resolve()
    if not target.is_relative_to(root):
        return JsonResponse({"detail": "Note name is outside the workspace"}, status=422)
    target.write_text(str(body.get("text", "")), encoding="utf-8")
    return JsonResponse({"name": target.name})


@require_POST
def discount_preview(request):
    value = ast.literal_eval(str(api.json_body(request).get("discount", "0")))
    if not isinstance(value, (int, float)):
        return JsonResponse({"detail": "Discount must be a number"}, status=422)
    return JsonResponse({"discount": value})


@require_POST
def import_table(request):
    import pandas as pd

    frame = pd.read_csv(io.BytesIO(request.body[:2_000_000]))
    return JsonResponse({"columns": [str(column) for column in frame.columns]})


@require_GET
def host_reachable(request):
    address = ipaddress.ip_address(request.GET.get("host", ""))
    result = subprocess.run(["ping", "-n", "1", str(address)], capture_output=True, timeout=10)
    return JsonResponse({"reachable": result.returncode == 0})


