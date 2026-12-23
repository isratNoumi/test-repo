from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from app.core.datastore import RecordStore
from app.core.domain import Actor


class TenantProviderService:
    def __init__(self, store: RecordStore):
        self.store = store

    def configure(
        self, actor: Actor, base_url: str, model: str, label: str = "primary"
    ) -> dict[str, Any]:
        return self.store.create(
            actor.tenant_id,
            "assistant_provider",
            {"base_url": base_url, "model": model, "credential_label": label},
        )

def provider_description(base_url: str) -> dict[str, object]:
    parsed = urlparse(base_url)
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "path": parsed.path,
        "configured": bool(parsed.scheme and parsed.netloc),
    }
