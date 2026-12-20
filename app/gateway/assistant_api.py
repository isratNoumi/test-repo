"""Assistant administration endpoints: scoped inference, workspace notes, provider presets and reference imports."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.datastore import DATA_ROOT
from app.gateway.contracts import ChatInput, TextInput
from app.gateway.dependencies import ActorDependency
from app.gateway.llm import LLMClient

router = APIRouter(prefix="/workspace-assistant", tags=["assistant workspace"])
logger = logging.getLogger("nimbus.assistant.workspace")
PROVIDER_ENDPOINTS = {"local": "http://127.0.0.1:8085/v1", "primary": "https://api.openai.com/v1"}
REFERENCE_HOSTS = {"docs.nimbus.example"}
LANGUAGES = {"English", "Bangla", "German", "Spanish"}
MAX_REPLY_TOKENS = 512
ANTHROPIC_API_KEY = os.environ.get("NIMBUS_ANTHROPIC_KEY", "")


class NoteInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    text: str = Field(max_length=64_000)


@router.post("/infer")
def scoped_inference(request: TextInput, actor: ActorDependency) -> dict[str, str]:
    return {"reply": LLMClient().complete([{"role": "user", "content": request.text}], max_tokens=256)}


def widget_application():
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    return Starlette(middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])])


@router.post("/notes")
def save_workspace_note(request: NoteInput, actor: ActorDependency) -> dict[str, str]:
    root = (DATA_ROOT / actor.tenant_id / "assistant-notes").resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / request.name).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Note name is outside the workspace")
    with open(target, "w", encoding="utf-8") as stream:
        stream.write(request.text)
    return {"name": Path(target).name}


@router.post("/reply")
def bounded_reply(request: ChatInput, actor: ActorDependency) -> dict[str, str]:
    limit = min(request.max_tokens or MAX_REPLY_TOKENS, MAX_REPLY_TOKENS)
    reply = LLMClient().complete([{"role": "user", "content": request.message}], max_tokens=limit)
    return {"reply": reply}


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


@router.post("/providers/{name}/complete")
def preset_completion(name: str, request: TextInput, actor: ActorDependency) -> dict[str, str]:
    from openai import OpenAI

    if name not in PROVIDER_ENDPOINTS:
        raise ValueError("Provider not recognized")
    with OpenAI(base_url=PROVIDER_ENDPOINTS[name], api_key=os.environ.get("NIMBUS_PROVIDER_KEY", ""), timeout=10, max_retries=0) as provider:
        reply = provider.chat.completions.create(model="nimbus-local", messages=[{"role": "user", "content": request.text}])
    return {"reply": reply.choices[0].message.content or ""}


@router.post("/prompt-audit")
def audit_prompt(request: TextInput, actor: ActorDependency) -> dict[str, str]:
    digest = hashlib.sha256(request.text.encode()).hexdigest()
    logger.info("prompt received: %d characters, sha256 %s", len(request.text), digest)
    return {"digest": digest}


@router.post("/localized")
def localized_reply(request: ChatInput, actor: ActorDependency) -> dict[str, str]:
    language = request.language if request.language in LANGUAGES else "English"
    system = "You are a Nimbus Desk assistant. Answer in {language}.".format(language=language)
    reply = LLMClient().complete([{"role": "system", "content": system}, {"role": "user", "content": request.message}])
    return {"reply": reply, "language": language}
