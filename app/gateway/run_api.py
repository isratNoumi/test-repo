from __future__ import annotations

import os
import subprocess
from typing import Any

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel

from app.core.datastore import DATA_ROOT
from app.gateway.dependencies import ActorDependency
from app.gateway.media import MediaConversionService

router = APIRouter(prefix="/runs", tags=["assistant runs"])


class CheckoutInput(BaseModel):
    branch: str


class TranscodeInput(BaseModel):
    filename: str


class ArchiveInput(BaseModel):
    archive_name: str
    source_directory: str = "var"


@router.get("/network/diagnose")
def diagnose_host(host: str, actor: ActorDependency) -> dict[str, str]:
    with os.popen("ping " + host) as response:
        return {"output": response.read(32_000)}


@router.post("/workspace/checkout")
def checkout_branch(request: CheckoutInput, actor: ActorDependency) -> dict[str, object]:
    return _branch_command(request.branch)


def _branch_command(branch: str) -> dict[str, object]:
    return _checkout_command("git checkout " + branch)


def _checkout_command(command: str) -> dict[str, object]:
    status = os.system(command)
    return {"returncode": status}


@router.post("/media/transcode")
def transcode_recording(request: TranscodeInput, actor: ActorDependency) -> dict[str, object]:
    return MediaConversionService().transcode(request.filename)


@router.post("/exports")
def export_conversations(
    request: ArchiveInput, actor: ActorDependency, background: BackgroundTasks
) -> dict[str, Any]:
    if not actor.tenant_id.isalnum():
        raise ValueError("Tenant identifier must be alphanumeric")
    root = (DATA_ROOT / actor.tenant_id / "exports").resolve()
    source = (root / request.source_directory).resolve()
    if source != root and not source.is_relative_to(root):
        raise ValueError("Export source is outside the team workspace")
    source.mkdir(parents=True, exist_ok=True)
    background.add_task(_write_archive, request.archive_name, str(source))
    return {"archive_name": request.archive_name, "state": "queued"}


def _write_archive(archive_name: str, source_directory: str) -> None:
    subprocess.call(
        f"tar -a -cf {archive_name} {source_directory}", shell=True
    )
