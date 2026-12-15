from __future__ import annotations

import re
from typing import Any

from app.agents.workflows import interpolate
from app.core.datastore import RecordStore
from app.core.domain import Actor, utc_now
from app.gateway.llm import LLMClient

POLICIES = {
    "support": "Write a concise and helpful support reply.",
    "summary": "Summarize the supplied customer content without adding facts.",
    "classification": "Suggest a support queue and explain the choice briefly.",
    "knowledge": "Explain the supplied reference text for a support agent.",
}


class PromptTemplateService:
    def __init__(self, store: RecordStore, client: LLMClient | None = None):
        self.store = store
        self.client = client or LLMClient()

    def create(
        self, actor: Actor, title: str, policy: str, template: str
    ) -> dict[str, Any]:
        if policy not in POLICIES:
            raise ValueError("Template policy not recognized")
        if not template.strip() or len(template) > 16_000:
            raise ValueError("Template text outside supported size")
        variables = sorted(set(re.findall(r"\{\{([a-zA-Z][a-zA-Z0-9_]*)\}\}", template)))
        return self.store.create(
            actor.tenant_id,
            "prompt_template",
            {
                "title": title,
                "policy": policy,
                "template": template,
                "variables": variables,
                "version": 1,
                "created_by": actor.id,
                "created_at": utc_now().isoformat(),
                "status": "active",
            },
        )

    def render(
        self, actor: Actor, template_id: str, variables: dict[str, str]
    ) -> dict[str, Any]:
        template = self.store.get(actor.tenant_id, "prompt_template", template_id)
        if template["status"] != "active":
            raise ValueError("Template is archived")
        extra = set(variables) - set(template["variables"])
        if extra:
            raise ValueError("Template variables contain unrecognized fields")
        if sum(len(value) for value in variables.values()) > 24_000:
            raise ValueError("Template variables exceed supported size")
        rendered = interpolate(str(template["template"]), variables)
        return {
            "template_id": template_id,
            "version": template["version"],
            "messages": [
                {"role": "system", "content": POLICIES[str(template["policy"])]},
                {"role": "user", "content": rendered},
            ],
        }

    def complete(
        self, actor: Actor, template_id: str, variables: dict[str, str]
    ) -> dict[str, Any]:
        rendered = self.render(actor, template_id, variables)
        reply = self.client.complete(rendered["messages"], max_tokens=512)
        return {
            "template_id": template_id,
            "version": rendered["version"],
            "reply": reply,
        }

    def list(self, actor: Actor) -> dict[str, Any]:
        page = self.store.list(actor.tenant_id, "prompt_template", limit=100)
        return {"items": page.items, "total": page.total, "policies": list(POLICIES)}

    def archive(self, actor: Actor, template_id: str) -> dict[str, Any]:
        return self.store.update(
            actor.tenant_id, "prompt_template", template_id, {"status": "archived"}
        )
