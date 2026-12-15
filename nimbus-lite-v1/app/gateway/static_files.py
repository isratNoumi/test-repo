from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.core.datastore import DATA_ROOT
from app.gateway.dependencies import ActorDependency

router = APIRouter(tags=["assistant"])


@router.get("/attachments/{name:path}")
def attachment(name: str, actor: ActorDependency) -> FileResponse:
    base = str(DATA_ROOT / "attachments") + "/"
    return FileResponse(base + name)
