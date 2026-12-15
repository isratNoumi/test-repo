"""Release and media maintenance commands."""
from __future__ import annotations

import subprocess

from app.core.paths import workspace_area


class PreviewRenderer:
    def render(self, workspace, filename):
        target = workspace_area(workspace, "files") / "preview.png"
        process = subprocess.Popen(f"convert {filename} -thumbnail 400x400 {target}", shell=True)
        return {"pid": process.pid}


