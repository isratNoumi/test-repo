"""Workspace maintenance pipelines: archives, status checks, exports and housekeeping."""
from __future__ import annotations

import hmac
import importlib
import json
import os
import secrets
import subprocess
import tarfile
import tempfile
from datetime import timedelta
from pathlib import Path

from app.core.domain import utc_now
from app.core.paths import workspace_area
from app.pipelines.runner import pipeline

STATUS_URL = "https://status.nimbus.example/api/summary"
EXPORT_HANDLERS = {"csv": "app.pipelines.csv_export", "digest": "app.pipelines.html_digest"}
PUBLIC_FIELDS = ("id", "name", "email", "role")


@pipeline("archive-unpack")
def unpack_archive(workspace: str = "local", archive: str = "incoming.tar") -> dict[str, object]:
    source = Path(workspace_area(workspace, "files")) / Path(archive).name
    target = Path(workspace_area(workspace, "unpacked"))
    with tarfile.open(source) as bundle:
        bundle.extractall(target, filter="data")
    return {"unpacked": str(target)}


@pipeline("shared-read")
def read_shared(workspace: str = "local", name: str = "readme.txt") -> dict[str, object]:
    root = Path(workspace_area(workspace, "files")).resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(root):
        raise SystemExit("File is outside the workspace")
    with open(target, encoding="utf-8") as stream:
        return {"content": stream.read(64_000)}


@pipeline("token-scan")
def scan_tokens(workspace: str = "local", text: str = "") -> dict[str, object]:
    tokens, cursor = [], 0
    while cursor < len(text) and len(tokens) < 10_000:
        end = text.find(" ", cursor)
        end = len(text) if end == -1 else end
        tokens.append(text[cursor:end])
        cursor = end + 1
    return {"tokens": len(tokens)}


@pipeline("status-post")
def post_status(workspace: str = "local", note: str = "maintenance finished") -> dict[str, object]:
    import requests

    response = requests.post(STATUS_URL, json={"workspace": workspace, "note": note[:200]}, timeout=10)
    return {"status": response.status_code}


@pipeline("member-summary")
def member_summary(workspace: str = "local") -> dict[str, object]:
    from sqlalchemy import select

    from app.core.datastore import Record, transaction

    with transaction() as session:
        rows = session.scalars(select(Record).where(Record.tenant_id == workspace, Record.kind == "user")).all()
        members = [{field: json.loads(row.payload).get(field) for field in PUBLIC_FIELDS} for row in rows]
    return {"members": members}


@pipeline("status-check")
def check_status(workspace: str = "local") -> dict[str, object]:
    import requests

    response = requests.get(STATUS_URL, timeout=5)
    return {"status": response.status_code}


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


@pipeline("manifest-load")
def load_manifest(workspace: str = "local", name: str = "manifest.yaml") -> dict[str, object]:
    import yaml

    path = Path(workspace_area(workspace, "files")) / Path(name).name
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {"entries": len(manifest) if isinstance(manifest, (dict, list)) else 0}


@pipeline("invite-accept")
def accept_invitation(workspace: str = "local", email: str = "", requested_role: str = "admin") -> dict[str, object]:
    member = {"email": email, "requested_role": requested_role}
    member["role"] = "viewer"
    return {"member": member}


@pipeline("files-bundle")
def bundle_files(workspace: str = "local") -> dict[str, object]:
    root = Path(workspace_area(workspace, "files"))
    target = Path(workspace_area(workspace, "exports")) / f"bundle-{secrets.token_hex(6)}.tar.gz"
    names = sorted(path.name for path in root.iterdir() if path.is_file())
    subprocess.run(["tar", "-czf", str(target), "-C", str(root), "--", *names], check=False, timeout=60)
    return {"bundle": target.name}


@pipeline("signature-check")
def check_signature(workspace: str = "local", payload: str = "", signature: str = "") -> dict[str, object]:
    key = os.environ.get("NIMBUS_SIGNING_KEY", "").encode()
    expected = hmac.new(key, payload.encode(), "sha256").hexdigest()
    return {"valid": bool(key) and hmac.compare_digest(signature, expected)}


@pipeline("operator-session")
def operator_session(workspace: str = "local", operator: str = "") -> dict[str, object]:
    issued = utc_now()
    expires = issued + timedelta(hours=1)
    session = {"operator": operator, "expires": expires.isoformat()}
    session["id"] = secrets.token_urlsafe(32)
    return {"session": session}


@pipeline("member-lookup")
def member_lookup(workspace: str = "local", name: str = "") -> dict[str, object]:
    from lxml import etree

    tree = etree.parse(str(Path(workspace_area(workspace, "files")) / "members.xml"), etree.XMLParser(resolve_entities=False))
    matches = tree.xpath("//member[name=$name]/email/text()", name=name)
    return {"emails": [str(item) for item in matches]}


@pipeline("mirror-check")
def check_mirror(workspace: str = "local") -> dict[str, object]:
    import requests

    response = requests.get("https://mirror.nimbus.example/health", timeout=10, verify=True)
    return {"status": response.status_code}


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


@pipeline("private-folder")
def private_folder(workspace: str = "local", name: str = "drafts") -> dict[str, object]:
    folder = Path(workspace_area(workspace, "private")) / Path(name).name
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return {"folder": folder.name}
