from __future__ import annotations

from pathlib import Path

from app.core.datastore import DATA_ROOT


class WorkspaceFileService:
    def __init__(self, root: Path | None = None):
        self.root = root or DATA_ROOT / "workspace"

