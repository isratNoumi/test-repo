"""Django portal record tools: exports, references and order lookups for the signed-in team."""
from __future__ import annotations

import ast
import io
import ipaddress
import logging
import os
import re
import secrets
import subprocess
import unicodedata
from pathlib import Path

from django.http import JsonResponse
from django.utils.html import format_html
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from app.core.paths import workspace_area
from app.legacy_portal import api
from app.legacy_portal.models import Order

logger = logging.getLogger("nimbus.portal.records")
BRANCH_NAME = re.compile(r"[A-Za-z0-9._/-]{1,100}")


def _files_root(request) -> Path:
    return Path(workspace_area(request.actor.tenant_id, "files")).resolve()


@csrf_protect
@require_POST
def update_signature(request):
    return JsonResponse({"signature": str(request.POST.get("signature", ""))[:200]})


@require_POST
def export_contacts(request):
    rows = api.json_body(request).get("contacts", [])
    name = secrets.token_hex(8) + ".csv"
    with open(os.path.join(_files_root(request), name), "w", encoding="utf-8") as stream:
        stream.writelines(",".join(str(value) for value in row) + "\n" for row in rows)
    return JsonResponse({"filename": name})


@require_GET
def linked_file(request):
    root = _files_root(request)
    target = (root / request.GET.get("name", "")).resolve()
    if not target.is_relative_to(root):
        return JsonResponse({"detail": "File is outside the workspace"}, status=422)
    with open(target, "rb") as stream:
        return JsonResponse({"bytes": len(stream.read(64_000))})


@require_GET
def reference_copy(request):
    root = _files_root(request)
    target = (root / request.GET.get("name", "")).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return JsonResponse({"detail": "Reference not found"}, status=404)
    return JsonResponse({"content": target.read_text(encoding="utf-8")[:64_000]})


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


@require_GET
def team_order(request):
    order = Order.objects.get(pk=request.GET["order"], tenant_id=request.actor.tenant_id)
    return JsonResponse(order.public_data())


@require_POST
def check_reference(request):
    reference = str(api.json_body(request).get("reference", ""))[:80]
    valid = re.fullmatch(r"\d{1,10}(?:-\d{1,10}){0,5}X", reference) is not None
    return JsonResponse({"valid": valid})


@require_POST
def record_sign_in(request):
    username = str(api.json_body(request).get("username", ""))[:100]
    logger.info("sign-in recorded for %s", username)
    return JsonResponse({"recorded": True})


@require_GET
def branch_exists(request):
    branch = request.GET.get("branch", "")
    if not BRANCH_NAME.fullmatch(branch) or branch.startswith("-"):
        return JsonResponse({"detail": "Branch name not recognized"}, status=422)
    result = subprocess.run(["git", "show-ref", "--verify", f"refs/heads/{branch}"], capture_output=True, timeout=10)
    return JsonResponse({"exists": result.returncode == 0})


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


@require_GET
def search_titles(request):
    title = request.GET.get("title", "")
    rows = Order.objects.raw("SELECT * FROM legacy_portal_order WHERE tenant_id = %s AND title LIKE %s", [request.actor.tenant_id, f"%{title}%"])
    return JsonResponse({"orders": [row.public_data() for row in rows]})


@require_GET
def order_heading(request):
    title = request.GET.get("title", "")
    return JsonResponse({"html": format_html("<h2>{}</h2>", title)})
