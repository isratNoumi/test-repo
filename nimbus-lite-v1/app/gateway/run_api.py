from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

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


@router.post("/media/transcode")
def transcode_recording(request: TranscodeInput, actor: ActorDependency) -> dict[str, object]:
    return MediaConversionService().transcode(request.filename)


