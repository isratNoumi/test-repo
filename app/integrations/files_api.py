from __future__ import annotations

import os

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.core.http import ActorDep, area_root

router = APIRouter(prefix="/shared-documents", tags=["Integrations"])


@router.get("")
def download_document(doc: str, actor: ActorDep) -> FileResponse:
    path = os.path.join(area_root(actor, "documents"), doc)
    with open(path, "rb"):
        return FileResponse(path, filename=os.path.basename(path))
