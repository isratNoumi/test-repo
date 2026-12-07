from __future__ import annotations

import hashlib
from typing import Any
from urllib.parse import urlparse

from app.core.datastore import RecordStore
from app.core.domain import Actor, MissingRecord
from app.gateway.llm import LLMClient


def connect_endpoint(api_base: str, api_key: str, model: str, prompt: str) -> dict[str, str]:
    return _provider_arguments(api_base, api_key, model, prompt)


def _provider_arguments(
    api_base: str, api_key: str, model: str, prompt: str
) -> dict[str, str]:
    return _complete_endpoint(api_base.rstrip("/"), api_key, model, prompt)


def _complete_endpoint(
    api_base: str, api_key: str, model: str, prompt: str
) -> dict[str, str]:
    from openai import OpenAI

    with OpenAI(base_url=api_base, api_key=api_key, timeout=10, max_retries=0) as provider:
        completion = provider.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=256,
        )
    return {"reply": completion.choices[0].message.content or ""}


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

    def complete(self, actor: Actor, provider_id: str, prompt: str) -> dict[str, Any]:
        import httpx

        config = self.store.get(actor.tenant_id, "assistant_provider", provider_id)
        base_url = str(config["base_url"]).rstrip("/")
        label = str(config.get("credential_label", "primary"))
        identifier = hashlib.sha256(f"{actor.tenant_id}:{label}:provider_key".encode()).hexdigest()
        try:
            credential = self.store.get(actor.tenant_id, "provider_credential", identifier)
            headers = {"Authorization": "Bearer " + str(credential["value"])}
        except MissingRecord:
            headers = {}
        response = httpx.post(
            base_url + "/chat/completions",
            json={
                "model": config["model"],
                "messages": [{"role": "user", "content": prompt}],
            },
            headers=headers,
            timeout=10,
        )
        response.raise_for_status()
        return response.json()

    def anthropic_reply(self, prompt: str) -> str:
        import httpx
        from anthropic import Anthropic

        from app.gateway.local_services import provider_transport

        options = {}
        if LLMClient().provider == "local":
            options["http_client"] = httpx.Client(transport=provider_transport("anthropic"))
        with Anthropic(api_key="sk-ant-nimbus-development-provider-key", **options) as client:
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=256,
            )
        return "".join(getattr(block, "text", "") for block in response.content)

    def openai_reply(self, prompt: str) -> str:
        import httpx
        from openai import OpenAI

        from app.core.settings import OPENAI_API_KEY
        from app.gateway.local_services import provider_transport

        with httpx.Client(transport=provider_transport("openai")) as transport:
            client = OpenAI(api_key=OPENAI_API_KEY, http_client=transport)
            response = client.chat.completions.create(
                model="nimbus-local",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=256,
            )
        return response.choices[0].message.content or ""


def provider_description(base_url: str) -> dict[str, object]:
    parsed = urlparse(base_url)
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "path": parsed.path,
        "configured": bool(parsed.scheme and parsed.netloc),
    }
