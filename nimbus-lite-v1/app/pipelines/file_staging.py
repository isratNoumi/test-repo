"""Stage invoice, statement and template files for export, and restore archived workspaces."""
from __future__ import annotations

import json
import os
from pathlib import Path

from app.core.paths import workspace_area
from app.pipelines.runner import pipeline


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


