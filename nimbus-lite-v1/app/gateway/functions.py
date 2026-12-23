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


def dispatch_function(
    registry: dict[str, Callable[..., Any]], name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    if name not in registry:
        raise ValueError("Function not registered")
    return {"function": name, "result": registry[name](**arguments)}
