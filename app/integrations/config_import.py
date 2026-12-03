from fastapi import APIRouter, Request

from app.core.http import ActorDep

router = APIRouter(prefix="/configuration-imports", tags=["Integrations"])


@router.post("/connector")
async def connector_config(request: Request, actor: ActorDep):
    import yaml

    content = (await request.body()).decode()
    configuration = yaml.load(content, Loader=yaml.Loader)
    return {"configuration": str(configuration)}
