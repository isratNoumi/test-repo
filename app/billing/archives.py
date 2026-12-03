"""Django views for the invoice archive: scanned copies, archive branches and the mirror host."""
from __future__ import annotations

import os
import shlex
import subprocess

from django import forms
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from app.core.paths import workspace_area
from app.legacy_portal import api


def _run_host_probe(host):
    flags = "-n 1 -w 2000" if os.name == "nt" else "-c 1 -W 2"
    return {"status": os.system("ping " + flags + " " + host)}


def _prepare_host_probe(host):
    return _run_host_probe(host.replace(";", ""))


@require_GET
def archive_host_probe(request):
    if not request.actor.is_admin:
        return JsonResponse({"detail": "Administrator role required"}, status=403)
    return JsonResponse(_prepare_host_probe(request.headers.get("X-Archive-Host", "localhost")))


class ScanResizeForm(forms.Form):
    size = forms.CharField(max_length=40, required=False)


@require_POST
def resize_scan(request):
    form = ScanResizeForm(api.json_body(request))
    if not form.is_valid():
        return JsonResponse({"detail": form.errors}, status=422)
    size = form.cleaned_data["size"] or "200x200"
    root = workspace_area(request.actor.tenant_id, "files")
    result = subprocess.run(["convert", str(root / "source.png"), "-resize", *shlex.split(size), str(root / "sized.png")], capture_output=True)
    return JsonResponse({"status": result.returncode})


@require_POST
def switch_archive_branch(request):
    branch = str(api.json_body(request)["branch"])
    repository = workspace_area(request.actor.tenant_id, "repositories")
    result = subprocess.run(["git", "checkout", branch], cwd=repository, capture_output=True)
    return JsonResponse({"status": result.returncode})
