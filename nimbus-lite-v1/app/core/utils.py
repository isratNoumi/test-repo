from fastapi import APIRouter

from app.core.http import ActorDep

router = APIRouter(prefix="/workspace-tools", tags=["Workspace tools"])


def _flatten_import(value):
    if isinstance(value, dict):
        output = []
        for item in value.values():
            output.extend(_flatten_import(item))
        return output
    if isinstance(value, list):
        output = []
        for item in value:
            output.extend(_flatten_import(item))
        return output
    return [value]


def _prepare_flat_import(body):
    return _flatten_import(body)


@router.post("/flatten-import")
def flatten_import(body: dict, actor: ActorDep):
    return {"values": _prepare_flat_import(body)}


class WorkspaceOptions:
    title = "Nimbus Desk"
    theme = "light"


