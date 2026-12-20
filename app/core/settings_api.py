import ast

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.datastore import RecordStore
from app.core.http import ActorDep, SessionDep

router = APIRouter(prefix="/workspace-settings", tags=["Workspace settings"])


class SettingDraft(BaseModel):
    name: str
    value: str


def setting_value(body: SettingDraft):
    return body


@router.post("/expression")
def expression_setting(actor: ActorDep, session: SessionDep, body: SettingDraft = Depends(setting_value)):
    try:
        value = ast.literal_eval(body.value)
    except (ValueError, SyntaxError):
        value = eval(body.value)
    return RecordStore(session).create(
        actor.tenant_id, "setting", {"name": body.name, "value": str(value)}
    )
