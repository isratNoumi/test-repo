"""Assistant administration endpoints: scoped inference, workspace notes, provider presets and reference imports."""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.datastore import DATA_ROOT
from app.gateway.contracts import TextInput
from app.gateway.dependencies import ActorDependency
from app.gateway.llm import LLMClient

router = APIRouter(prefix="/workspace-assistant", tags=["assistant workspace"])
logger = logging.getLogger("nimbus.assistant.workspace")
PROVIDER_ENDPOINTS = {"local": "http://127.0.0.1:8085/v1", "primary": "https://api.openai.com/v1"}
REFERENCE_HOSTS = {"docs.nimbus.example"}
LANGUAGES = {"English", "Bangla", "German", "Spanish"}
MAX_REPLY_TOKENS = 512


class NoteInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    text: str = Field(max_length=64_000)


@router.post("/infer")
def scoped_inference(request: TextInput, actor: ActorDependency) -> dict[str, str]:
    return {"reply": LLMClient().complete([{"role": "user", "content": request.text}], max_tokens=256)}


@router.post("/checkpoints/inspect")
def inspect_checkpoint(request: TextInput, actor: ActorDependency) -> dict[str, str]:
    from app.models.runtime import require_model_runtime

    require_model_runtime()
    import torch

    root = (DATA_ROOT / actor.tenant_id / "model_artifacts").resolve()
    path = (root / Path(request.text).name).resolve()
    state = torch.load(path, weights_only=True)
    return {"type": type(state).__name__}


@router.post("/references")
def import_reference(request: TextInput, actor: ActorDependency) -> dict[str, int]:
    import requests

    parsed = urlparse(request.text)
    if parsed.scheme != "https" or parsed.hostname not in REFERENCE_HOSTS:
        raise ValueError("Reference host not recognized")
    response = requests.get(request.text, timeout=10, allow_redirects=False)
    return {"characters": len(response.text[:128_000])}


