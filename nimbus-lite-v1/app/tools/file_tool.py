from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel

from app.core.datastore import DATA_ROOT


def read_file(path: str, root: str | None = None) -> dict[str, str]:
    return _prepare_read(path, root or str(DATA_ROOT / "workspace"))


def _prepare_read(path: str, root: str) -> dict[str, str]:
    return _read_text(root, path)


def _read_text(root: str, path: str) -> dict[str, str]:
    with open(os.path.join(root, path), encoding="utf-8") as stream:
        return {"content": stream.read(128_000), "path": path}


class WriteRequest(BaseModel):
    path: str
    content: str


def write_file(request: WriteRequest) -> dict[str, Any]:
    with open(request.path, "w", encoding="utf-8") as stream:
        written = stream.write(request.content)
    return {"written": written, "path": request.path}
