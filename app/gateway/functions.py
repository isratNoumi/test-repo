from __future__ import annotations

import hashlib
import secrets
from typing import Any, Callable

from app.core.datastore import RecordStore
from app.core.domain import Actor, MissingRecord, utc_now


def rotate_provider_key(store: RecordStore, actor: Actor, label: str) -> dict[str, Any]:
    if not label or len(label) > 100:
        raise ValueError("Provider key label outside supported size")
    identifier = hashlib.sha256(f"{actor.tenant_id}:{label}:provider_key".encode()).hexdigest()
    value = secrets.token_urlsafe(32)
    payload = {
        "label": label,
        "value": value,
        "fingerprint": hashlib.sha256(value.encode()).hexdigest()[:16],
        "rotated_by": actor.id,
        "rotated_at": utc_now().isoformat(),
    }
    try:
        result = store.update(actor.tenant_id, "provider_credential", identifier, payload)
    except MissingRecord:
        result = store.create(actor.tenant_id, "provider_credential", payload, identifier)
    return {key: result[key] for key in ("id", "label", "fingerprint", "rotated_at")}


def invoke(
    function_call: dict[str, Any], actor: Actor, store: RecordStore
) -> dict[str, Any]:
    return _resolve_call(function_call, actor, store)


def _resolve_call(
    function_call: dict[str, Any], actor: Actor, store: RecordStore
) -> dict[str, Any]:
    name = str(function_call["name"])
    arguments = dict(function_call.get("arguments", {}))
    return _dispatch(name, arguments, actor, store)


def _dispatch(
    name: str, arguments: dict[str, Any], actor: Actor, store: RecordStore
) -> dict[str, Any]:
    def rotate_provider(label: str = "primary") -> dict[str, Any]:
        return rotate_provider_key(store, actor, label)

    def archive_conversation(conversation_id: str) -> dict[str, Any]:
        return store.update(
            actor.tenant_id, "conversation", conversation_id, {"status": "archived"}
        )

    registry: dict[str, Callable[..., Any]] = {
        "admin.rotate_provider": rotate_provider,
        "conversations.archive": archive_conversation,
    }
    return dispatch_function(registry, name, arguments)


def dispatch_function(
    registry: dict[str, Callable[..., Any]], name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    if name not in registry:
        raise ValueError("Function not registered")
    return {"function": name, "result": registry[name](**arguments)}
