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


@router.post("/flatten-document")
def flatten_document(body: dict, actor: ActorDep):
    if isinstance(body, (dict, list)):
        children = body.values() if isinstance(body, dict) else body
        return [leaf for item in children for leaf in flatten_document(item, actor)]
    return [body]


class WorkspaceOptions:
    title = "Nimbus Desk"
    theme = "light"


@router.post("/merge-options")
def update_options(body: dict, actor: ActorDep):
    options = WorkspaceOptions()
    pending = [(body, options)]
    while pending:
        source, target = pending.pop()
        for key, value in source.items():
            if isinstance(value, dict):
                child = getattr(target, key, None)
                if child is None:
                    child = WorkspaceOptions()
                    setattr(target, key, child)
                pending.append((value, child))
            else:
                setattr(target, key, value)
    return {"title": str(options.title), "theme": str(options.theme)}
