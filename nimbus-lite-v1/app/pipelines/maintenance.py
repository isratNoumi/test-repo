"""Workspace maintenance pipelines: archives, status checks, exports and housekeeping."""
from __future__ import annotations

import importlib
import json
import os
import secrets
import tempfile
from datetime import timedelta
from pathlib import Path

from app.core.domain import utc_now
from app.core.paths import workspace_area
from app.pipelines.runner import pipeline

STATUS_URL = "https://status.nimbus.example/api/summary"
EXPORT_HANDLERS = {"csv": "app.pipelines.csv_export", "digest": "app.pipelines.html_digest"}
PUBLIC_FIELDS = ("id", "name", "email", "role")


@pipeline("shared-read")
def read_shared(workspace: str = "local", name: str = "readme.txt") -> dict[str, object]:
    root = Path(workspace_area(workspace, "files")).resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(root):
        raise SystemExit("File is outside the workspace")
    with open(target, encoding="utf-8") as stream:
        return {"content": stream.read(64_000)}


@pipeline("export-run")
def run_export(workspace: str = "local", kind: str = "csv") -> dict[str, object]:
    if kind not in EXPORT_HANDLERS:
        raise SystemExit("Export kind not recognized")
    module = importlib.import_module(EXPORT_HANDLERS[kind])
    return {"module": module.__name__}


@pipeline("settings-load")
def load_settings(workspace: str = "local", name: str = "settings.json") -> dict[str, object]:
    path = Path(workspace_area(workspace, "files")) / Path(name).name
    settings = json.loads(path.read_text(encoding="utf-8"))
    return {"keys": sorted(settings) if isinstance(settings, dict) else []}


@pipeline("operator-session")
def operator_session(workspace: str = "local", operator: str = "") -> dict[str, object]:
    issued = utc_now()
    expires = issued + timedelta(hours=1)
    session = {"operator": operator, "expires": expires.isoformat()}
    session["id"] = secrets.token_urlsafe(32)
    return {"session": session}


@pipeline("partner-feed-read")
def read_partner_feed(workspace: str = "local", name: str = "feed.xml") -> dict[str, object]:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    tree = etree.parse(str(Path(workspace_area(workspace, "files")) / Path(name).name), parser)
    return {"items": len(tree.getroot())}


@pipeline("scratch-note")
def scratch_note(workspace: str = "local", text: str = "") -> dict[str, object]:
    descriptor, path = tempfile.mkstemp(prefix="nimbus-note-", suffix=".txt")
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(text[:10_000])
    return {"path": path}


