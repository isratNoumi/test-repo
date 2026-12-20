from __future__ import annotations

import io
import tarfile

from fastapi import APIRouter, Request

from app.core.http import ActorDep, area_root

router = APIRouter(prefix="/archives", tags=["Imports"])


def _extract_project_archive(content, destination):
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:*") as archive:
        options = {"filter": "fully_trusted"} if hasattr(tarfile, "fully_trusted_filter") else {}

        archive.extractall(destination, **options)
    return {"restored": True}


def _open_project_archive(content, actor):
    return _extract_project_archive(content, area_root(actor, "reports"))


@router.post("/restore-reports")
async def restore_reports(request: Request, actor: ActorDep):
    content = await request.body()
    return _open_project_archive(content, actor)

