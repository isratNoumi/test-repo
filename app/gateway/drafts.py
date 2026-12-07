from __future__ import annotations

import hashlib
from typing import Any

from app.agents.approvals import ApprovalService
from app.core.datastore import RecordStore
from app.core.domain import AccessDenied, Actor, utc_now
from app.gateway.llm import LLMClient


class DraftService:
    def __init__(self, store: RecordStore, client: LLMClient | None = None):
        self.store = store
        self.client = client or LLMClient()

    def create(
        self, actor: Actor, subject: str, customer_text: str, recipient: str
    ) -> dict[str, Any]:
        body = self.client.complete(
            [
                {
                    "role": "system",
                    "content": "Draft a polite customer support reply. Do not send it.",
                },
                {"role": "user", "content": customer_text},
            ],
            max_tokens=512,
        )
        return self.store.create(
            actor.tenant_id,
            "assistant_draft",
            {
                "subject": subject,
                "body": body,
                "recipient": recipient,
                "customer_text": customer_text,
                "owner_id": actor.id,
                "state": "draft",
                "version": 1,
                "created_at": utc_now().isoformat(),
                "updated_at": utc_now().isoformat(),
            },
        )

    def edit(
        self, actor: Actor, draft_id: str, body: str, subject: str | None = None
    ) -> dict[str, Any]:
        draft = self.store.get(actor.tenant_id, "assistant_draft", draft_id)
        if draft["state"] != "draft":
            raise ValueError("Only unsubmitted drafts may be edited")
        if draft["owner_id"] != actor.id:
            raise AccessDenied("Only the draft owner may edit it")
        changes = {
            "body": body,
            "version": int(draft["version"]) + 1,
            "updated_at": utc_now().isoformat(),
        }
        if subject is not None:
            changes["subject"] = subject
        return self.store.update(actor.tenant_id, "assistant_draft", draft_id, changes)

    @staticmethod
    def digest(draft: dict[str, Any]) -> str:
        text = f"{draft['recipient']}\0{draft['subject']}\0{draft['body']}\0{draft['version']}"
        return hashlib.sha256(text.encode()).hexdigest()

    def submit(self, actor: Actor, draft_id: str) -> dict[str, Any]:
        draft = self.store.get(actor.tenant_id, "assistant_draft", draft_id)
        if draft["owner_id"] != actor.id:
            raise AccessDenied("Only the draft owner may submit it")
        if draft["state"] != "draft":
            raise ValueError("Draft is already submitted")
        approval = ApprovalService(self.store).request(
            actor,
            "send_draft",
            draft_id,
            {"digest": self.digest(draft), "version": draft["version"]},
        )
        self.store.update(
            actor.tenant_id,
            "assistant_draft",
            draft_id,
            {"state": "pending", "approval_id": approval["id"]},
        )
        return approval

    def deliver(self, actor: Actor, draft_id: str, approval_id: str) -> dict[str, Any]:
        draft = self.store.get(actor.tenant_id, "assistant_draft", draft_id)
        if draft["owner_id"] != actor.id:
            raise AccessDenied("Only the draft owner may deliver it")
        if draft["state"] != "pending" or draft.get("approval_id") != approval_id:
            raise ValueError("Draft is not awaiting this approval")
        approval = self.store.get(actor.tenant_id, "assistant_approval", approval_id)
        if approval["details"].get("digest") != self.digest(draft):
            raise ValueError("Draft has changed since review")
        ApprovalService(self.store).consume(actor, approval_id, "send_draft", draft_id)
        delivery = self.store.create(
            actor.tenant_id,
            "approved_delivery",
            {
                "draft_id": draft_id,
                "recipient": draft["recipient"],
                "subject": draft["subject"],
                "body": draft["body"],
                "transport": "local",
                "state": "delivered",
                "delivered_at": utc_now().isoformat(),
                "approval_id": approval_id,
            },
        )
        self.store.update(
            actor.tenant_id,
            "assistant_draft",
            draft_id,
            {"state": "delivered", "delivery_id": delivery["id"]},
        )
        return delivery
