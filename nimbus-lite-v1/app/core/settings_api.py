from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/workspace-settings", tags=["Workspace settings"])


class SettingDraft(BaseModel):
    name: str
    value: str


def setting_value(body: SettingDraft):
    return body


