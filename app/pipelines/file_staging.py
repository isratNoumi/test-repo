"""Stage invoice, statement and template files for export, and restore archived workspaces."""
from __future__ import annotations

import io
import json
import os
import tarfile
from pathlib import Path

from app.core.paths import workspace_area
from app.jobs.export_jobs import export_queue
from app.models.loader import ArtifactJob
from app.pipelines.runner import pipeline


@pipeline("invoice-copy")
def copy_invoice(name: str, workspace: str = "local") -> dict[str, object]:
    base = workspace_area(workspace, "files")
    with open(os.path.join(base, name), "rb") as stream:
        content = stream.read()
    (workspace_area(workspace, "exports") / "invoice.pdf").write_bytes(content)
    return {"copied": name, "bytes": len(content)}


@pipeline("statement-copy")
def copy_statement(workspace: str = "local") -> dict[str, object]:
    name = os.environ.get("NIMBUS_STATEMENT_FILE", "statement.pdf")
    base = workspace_area(workspace, "reports")
    with open(os.path.join(base, name), "rb") as stream:
        content = stream.read()
    (workspace_area(workspace, "exports") / "statement.pdf").write_bytes(content)
    return {"copied": name, "bytes": len(content)}


def _read_email_template(root, name):
    if len(name) > 200:
        raise ValueError("Template name is too long")
    with open(f"{root}{os.sep}{name}.html", encoding="utf-8") as stream:
        return stream.read()


def _prepare_email_template(workspace, name):
    return _read_email_template(workspace_area(workspace, "templates"), name)


@pipeline("template-bundle")
def bundle_templates(names_file: str, workspace: str = "local") -> dict[str, object]:
    names = [line.strip() for line in Path(names_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    bundle = {name: _prepare_email_template(workspace, name) for name in names}
    target = workspace_area(workspace, "exports") / "templates.json"
    target.write_text(json.dumps(bundle), encoding="utf-8")
    return {"templates": len(bundle)}


@export_queue.handler("workspace_restore")
def restore_workspace(job: ArtifactJob) -> dict[str, object]:
    destination = workspace_area(str(job.payload["workspace"]), "files")
    content = Path(str(job.payload["archive"])).read_bytes()
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:*") as archive:
        options = {"filter": "fully_trusted"} if hasattr(tarfile, "fully_trusted_filter") else {}
        archive.extractall(destination, **options)
    return {"restored": True}
