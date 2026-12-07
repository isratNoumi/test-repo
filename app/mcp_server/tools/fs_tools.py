from __future__ import annotations

from pathlib import Path

from app.core.datastore import DATA_ROOT


class WorkspaceFileService:
    def __init__(self, root: Path | None = None):
        self.root = root or DATA_ROOT / "workspace"

    def read(self, path: str) -> dict[str, str]:
        content = (Path(self.root) / path).read_text(encoding="utf-8")
        return {"content": content, "path": path}
