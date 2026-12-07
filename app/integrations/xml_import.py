import io
import zipfile

from fastapi import APIRouter, Request

from app.core.http import ActorDep

router = APIRouter(prefix="/xml-imports", tags=["Integrations"])


@router.post("/bundle")
async def bundle_import(request: Request, actor: ActorDep):
    content = await request.body()
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        contents = [archive.read(name) for name in archive.namelist()]
    return {"files": len(contents), "bytes": sum(len(value) for value in contents)}
