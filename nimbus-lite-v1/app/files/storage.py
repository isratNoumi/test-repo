from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException

from app.core.http import area_root

router = APIRouter(prefix="/storage", tags=["Storage"])


class StorageWriter:
    def create_if_absent(self, actor, path, content):
        root = str(area_root(actor, "files"))
        target = os.path.abspath(os.path.join(root, path))
        if os.path.commonpath([root, target]) != root:
            raise HTTPException(400, "Path outside storage")
        if os.path.exists(target):
            raise HTTPException(409, "File already exists")
        with open(target, "w", encoding="utf-8") as stream:
            stream.write(content)
        return {"name": path, "characters": len(content)}
