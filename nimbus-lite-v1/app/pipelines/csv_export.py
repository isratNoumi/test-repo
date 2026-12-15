"""Contributor sheets built from repository history."""
from __future__ import annotations

import csv
import subprocess

from app.core.paths import workspace_area
from app.pipelines.runner import pipeline


@pipeline("contributor-sheet")
def contributor_sheet(workspace: str = "local", limit: str = "200") -> dict[str, object]:
    history = subprocess.run(
        ["git", "log", f"-{int(limit)}", "--format=%an%x09%ae%x09%cn"],
        cwd=workspace_area(workspace, "repositories"), capture_output=True, text=True, check=False,
    )
    target = workspace_area(workspace, "exports") / "contributors.csv"
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Name", "Email", "Organization"])
        for line in history.stdout.splitlines():
            name, email, organization = (line.split("\t") + ["", "", ""])[:3]
            writer.writerow([name, email, organization])
    return {"sheet": target.name}
