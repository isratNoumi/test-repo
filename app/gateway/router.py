from __future__ import annotations

import base64
import json
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel, Field

from app.accounts.scopes import ScopeExchangeService
from app.agents.api import router as agents_router
from app.core.domain import Actor
from app.core.identity import require_admin
from app.core.settings import settings
from app.gateway import cache, functions, providers, static_files
from app.gateway.batch_api import BatchCompletionService
from app.gateway.contracts import (
    BatchInput,
    ChatInput,
    ConversationCreate,
    ConversationPatch,
    FeedbackInput,
    FunctionInput,
    MessageCreate,
    ProviderInput,
    TextInput,
)
from app.gateway.dependencies import (
    ActorDependency,
    ConversationDependency,
    SessionDependency,
    StoreDependency,
)
from app.gateway.llm import LLMClient
from app.gateway.middleware import log_request
from app.gateway.actions_api import router as actions_router
from app.gateway.assistant_api import router as workspace_assistant_router
from app.gateway.operations_api import router as operations_router
from app.gateway.output_api import router as output_router
from app.gateway.product_api import router as product_router
from app.gateway.run_api import router as runs_router
from app.mcp_client.api import router as connections_router
from app.models.api import router as model_artifact_router
from app.models.local_runtime import LocalRuntimeMount
from app.models.registry_api import router as model_registry_router
from app.models.serving_api import router as model_serving_router
from app.rag.api import router as knowledge_router
from app.tools.api import router as tools_router

router = APIRouter()
assistant = APIRouter(
    prefix="/assistant", tags=["assistant"], dependencies=[Depends(log_request)]
)
AdminDependency = Annotated[Actor, Depends(require_admin)]


class ScopeInput(BaseModel):
    scopes: list[str] = Field(max_length=100)


class ProviderConfig(BaseModel):
    base_url: str
    model: str = "nimbus-local"
    credential_label: str = Field(default="primary", min_length=1, max_length=100)


class ProviderPrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=24_000)


class CacheImport(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    content_base64: str


@assistant.get("/info")
def assistant_information(actor: ActorDependency) -> dict[str, Any]:
    return {
        "product": "Nimbus Desk",
        "assistant": LLMClient().health(),
        "settings": settings.public_data(),
        "features": [
            "conversations",
            "knowledge",
            "workflows",
            "drafts",
            "tools",
            "connections",
            "evaluations",
        ],
        "mcp": {
            "http_url": "http://127.0.0.1:8090/mcp/",
            "health_url": "http://127.0.0.1:8090/health",
            "stdio_module": "app.mcp_server.stdio_app",
        },
    }


@assistant.post("/chat/cached")
def cached_chat(request: ChatInput, actor: ActorDependency) -> dict[str, Any]:
    with LLMClient() as client:
        identity = json.dumps(
            {"actor_id": actor.id, "request": request.model_dump()}, sort_keys=True
        )
        key = cache.response_key(actor.tenant_id, identity, client.model)
        storage_key = f"{actor.tenant_id}:{key}"
        value = cache.read_response(storage_key)
        if isinstance(value, dict) and isinstance(value.get("reply"), str):
            return {**value, "cached": True, "cache_key": key}
        # Cached answers use the standard support instructions so they stay valid for every persona.
        messages = [
            {"role": "system", "content": "You help the Nimbus Desk support team."},
            {"role": "user", "content": request.message},
        ]
        result = {"reply": client.complete(messages, max_tokens=256), "provider": client.provider}
        cache.store_response(storage_key, result, ttl=300)
        return {**result, "cached": False, "cache_key": key}


@assistant.post("/chat/batch")
def batch_chat(request: BatchInput, actor: ActorDependency) -> dict[str, Any]:
    return BatchCompletionService(LLMClient(model=request.model)).complete(request.prompts)


@assistant.post("/functions")
def invoke_function(
    request: FunctionInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return functions.invoke(request.function_call, actor, store)


@assistant.post("/conversations")
def create_conversation(
    request: ConversationCreate, actor: ActorDependency, service: ConversationDependency
) -> dict[str, Any]:
    return service.create(actor, request.title, request.labels)


@assistant.get("/conversations")
def list_conversations(
    actor: ActorDependency,
    service: ConversationDependency,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    return service.list(actor, offset, limit)


@assistant.get("/conversations/{conversation_id}")
def conversation_detail(
    conversation_id: str, actor: ActorDependency, service: ConversationDependency
) -> dict[str, Any]:
    return service.detail(actor, conversation_id)


@assistant.patch("/conversations/{conversation_id}")
def patch_conversation(
    conversation_id: str,
    request: ConversationPatch,
    actor: ActorDependency,
    service: ConversationDependency,
) -> dict[str, Any]:
    return service.patch(actor, conversation_id, request.model_dump(exclude_none=True))


@assistant.post("/conversations/{conversation_id}/messages")
def append_message(
    conversation_id: str,
    request: MessageCreate,
    actor: ActorDependency,
    service: ConversationDependency,
) -> dict[str, Any]:
    return service.append(
        actor,
        conversation_id,
        request.content,
        request.parent_id,
        request.idempotency_key,
    )


@assistant.post("/conversations/{conversation_id}/feedback")
def record_feedback(
    conversation_id: str,
    request: FeedbackInput,
    actor: ActorDependency,
    service: ConversationDependency,
) -> dict[str, Any]:
    return service.feedback(
        actor, conversation_id, request.message_id, request.rating, request.note
    )


@assistant.get("/conversations/{conversation_id}/export")
def export_conversation(
    conversation_id: str, actor: ActorDependency, service: ConversationDependency
) -> dict[str, Any]:
    return service.export(actor, conversation_id)


@assistant.get("/statistics")
def conversation_statistics(
    actor: ActorDependency, service: ConversationDependency
) -> dict[str, Any]:
    return service.statistics(actor)


@assistant.post("/providers/connect")
def connect_provider(
    request: ProviderInput, actor: ActorDependency
) -> dict[str, str]:
    return providers.connect_endpoint(
        request.api_base, request.api_key, request.model, request.prompt
    )


@assistant.post("/providers")
def configure_provider(
    request: ProviderConfig, actor: ActorDependency, store: StoreDependency
) -> dict[str, Any]:
    return providers.TenantProviderService(store).configure(
        actor, request.base_url, request.model, request.credential_label
    )


@assistant.get("/providers")
def list_providers(actor: ActorDependency, store: StoreDependency) -> dict[str, Any]:
    return {"items": store.list(actor.tenant_id, "assistant_provider", limit=100).items}


@assistant.post("/provider-keys/{label}/rotate")
def rotate_team_provider_key(
    label: str, actor: AdminDependency, store: StoreDependency
) -> dict[str, Any]:
    return functions.rotate_provider_key(store, actor, label)


@assistant.post("/providers/{provider_id}/complete")
def tenant_provider_completion(
    provider_id: str,
    request: ProviderPrompt,
    actor: ActorDependency,
    store: StoreDependency,
) -> dict[str, Any]:
    return providers.TenantProviderService(store).complete(actor, provider_id, request.prompt)


@assistant.post("/provider-presets/anthropic")
def preset_provider_completion(
    request: TextInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, str]:
    return {"reply": providers.TenantProviderService(store).anthropic_reply(request.text)}


@assistant.post("/provider-presets/openai")
def local_provider_completion(
    request: TextInput, actor: ActorDependency, store: StoreDependency
) -> dict[str, str]:
    return {"reply": providers.TenantProviderService(store).openai_reply(request.text)}


@assistant.post("/tokens/narrow")
def narrow_scopes(
    request: ScopeInput, actor: ActorDependency, session: SessionDependency
) -> dict[str, Any]:
    return ScopeExchangeService(session).narrow(actor, request.scopes)


@assistant.post("/cache/import")
def import_response_cache(
    request: CacheImport, actor: AdminDependency
) -> dict[str, Any]:
    key = f"{actor.tenant_id}:{request.key}"
    value = base64.b64decode(request.content_base64, validate=True)
    cache.redis_client.set(key, value, ex=300)
    return {"key": request.key, "bytes": len(value)}


assistant.include_router(agents_router)
assistant.include_router(knowledge_router)
assistant.include_router(tools_router)
assistant.include_router(connections_router)
assistant.include_router(product_router)
assistant.include_router(operations_router)
assistant.include_router(runs_router)
assistant.include_router(output_router)
assistant.include_router(actions_router)
assistant.include_router(static_files.router)
assistant.include_router(workspace_assistant_router)
router.include_router(assistant)
router.include_router(model_serving_router)
router.include_router(model_registry_router)
router.include_router(model_artifact_router)
router.add_route(
    "/local-models/{path:path}",
    LocalRuntimeMount(),
    methods=["GET", "POST", "OPTIONS"],
)
