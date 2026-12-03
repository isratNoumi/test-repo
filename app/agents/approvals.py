from __future__ import annotations

import hashlib
import json
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import AccessDenied, Actor, MissingRecord, utc_now


class ApprovalService:
    def __init__(self, store: RecordStore):
        self.store = store

    def request(
        self, actor: Actor, action: str, target_id: str, details: dict[str, Any]
    ) -> dict[str, Any]:
        if action not in {"send_draft", "approve_refund", "publish_knowledge"}:
            raise ValueError("Approval action not recognized")
        if action == "send_draft":
            self.store.get(actor.tenant_id, "assistant_draft", target_id)
        elif action == "approve_refund":
            self.store.get(actor.tenant_id, "payment", target_id)
        else:
            self.store.get(actor.tenant_id, "knowledge_document", target_id)
        digest = hashlib.sha256(
            json.dumps(
                {
                    "action": action,
                    "target_id": target_id,
                    "details": details,
                    "requested_by": actor.id,
                    "tenant_id": actor.tenant_id,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
        try:
            previous = self.store.get(actor.tenant_id, "assistant_approval", digest)
            if previous["state"] == "pending":
                return previous
            raise ValueError("An approval for this exact action already exists")
        except MissingRecord:
            pass
        return self.store.create(
            actor.tenant_id,
            "assistant_approval",
            {
                "action": action,
                "target_id": target_id,
                "details": details,
                "digest": digest,
                "requested_by": actor.id,
                "requested_at": utc_now().isoformat(),
                "state": "pending",
                "reviewed_by": None,
                "reviewed_at": None,
                "review_note": "",
            },
            digest,
        )

    def review(
        self, actor: Actor, approval_id: str, accepted: bool, note: str
    ) -> dict[str, Any]:
        if not actor.is_admin and "approvals:review" not in actor.scopes:
            raise AccessDenied("Approval review permission required")
        approval = self.store.get(actor.tenant_id, "assistant_approval", approval_id)
        if approval["requested_by"] == actor.id:
            raise AccessDenied("A different person must review this action")
        if approval["state"] != "pending":
            raise ValueError("Only pending requests may be reviewed")
        return self.store.update(
            actor.tenant_id,
            "assistant_approval",
            approval_id,
            {
                "state": "approved" if accepted else "rejected",
                "reviewed_by": actor.id,
                "reviewed_at": utc_now().isoformat(),
                "review_note": note,
            },
        )

    def consume(self, actor: Actor, approval_id: str, action: str, target_id: str) -> dict[str, Any]:
        approval = self.store.get(actor.tenant_id, "assistant_approval", approval_id)
        if approval["requested_by"] != actor.id:
            raise AccessDenied("Only the requester may complete the action")
        if approval["state"] != "approved":
            raise ValueError("Action has not been approved")
        if approval["action"] != action or approval["target_id"] != target_id:
            raise ValueError("Approval does not match the requested action")
        return self.store.update(
            actor.tenant_id,
            "assistant_approval",
            approval_id,
            {"state": "consumed", "consumed_at": utc_now().isoformat()},
        )

    def list(self, actor: Actor, state: str | None = None) -> dict[str, Any]:
        items = self.store.list(actor.tenant_id, "assistant_approval", limit=100).items
        if not actor.is_admin and "approvals:review" not in actor.scopes:
            items = [item for item in items if item["requested_by"] == actor.id]
        if state is not None:
            items = [item for item in items if item["state"] == state]
        return {"items": items, "total": len(items)}

    def withdraw(self, actor: Actor, approval_id: str) -> dict[str, Any]:
        approval = self.store.get(actor.tenant_id, "assistant_approval", approval_id)
        if approval["requested_by"] != actor.id:
            raise AccessDenied("Only the requester may withdraw an action")
        if approval["state"] != "pending":
            raise ValueError("Only pending requests may be withdrawn")
        return self.store.update(
            actor.tenant_id,
            "assistant_approval",
            approval_id,
            {"state": "withdrawn", "withdrawn_at": utc_now().isoformat()},
        )
