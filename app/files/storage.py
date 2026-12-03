from __future__ import annotations

import os
import shutil

from fastapi import APIRouter, Form, HTTPException

from app.core.http import ActorDep, area_root

router = APIRouter(prefix="/storage", tags=["Storage"])


def _move_staged(source, destination):
    shutil.move(source, destination)
    return {"path": destination}


def _stage_move(actor, destination, content):
    root = area_root(actor, "files")
    staged = root / "incoming.part"
    staged.write_text(content, encoding="utf-8")
    return _move_staged(str(staged), destination)


@router.post("/relocate")
def relocate(actor: ActorDep, path: str = Form(), content: str = Form("")):
    return _stage_move(actor, path, content)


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
