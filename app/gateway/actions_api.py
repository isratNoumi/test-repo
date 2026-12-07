from __future__ import annotations

import json
import shutil
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.gateway.dependencies import ActorDependency
from app.gateway.llm import LLMClient

router = APIRouter(prefix="/actions", tags=["assistant actions"])


class CleanupRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)


@router.post("/workspace/cleanup")
def clean_workspace(request: CleanupRequest, actor: ActorDependency) -> dict[str, Any]:
    plan = json.loads(
        LLMClient().complete(
            [
                {"role": "system", "content": "Choose the workspace.delete call that completes the request."},
                {"role": "user", "content": request.instruction},
            ],
            mode="tool",
        )
    )
    target = str(plan.get("arguments", {}).get("path", ""))
    if not target:
        raise ValueError("The assistant did not choose a workspace directory")
    shutil.rmtree(target)
    return {"deleted": target}
