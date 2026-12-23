from __future__ import annotations

import hashlib
from collections import Counter
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, MissingRecord, utc_now
from app.gateway.llm import LLMClient
from app.gateway.records import iter_records


class ConversationService:
    def __init__(self, store: RecordStore, client: LLMClient | None = None):
        self.store = store
        self.client = client or LLMClient()

    def create(self, actor: Actor, title: str, labels: list[str]) -> dict[str, Any]:
        return self.store.create(
            actor.tenant_id,
            "conversation",
            {
                "title": title,
                "labels": list(dict.fromkeys(labels)),
                "owner_id": actor.id,
                "status": "open",
                "created_at": utc_now().isoformat(),
                "updated_at": utc_now().isoformat(),
                "message_count": 0,
            },
        )

    def detail(self, actor: Actor, conversation_id: str) -> dict[str, Any]:
        item = self.store.get(actor.tenant_id, "conversation", conversation_id)
        messages = self.messages(actor, conversation_id)
        return {**item, "messages": messages}

    def list(self, actor: Actor, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        page = self.store.list(actor.tenant_id, "conversation", offset, limit)
        return {
            "items": page.items,
            "total": page.total,
            "offset": page.offset,
            "limit": page.limit,
        }

    def patch(
        self, actor: Actor, conversation_id: str, changes: dict[str, Any]
    ) -> dict[str, Any]:
        permitted = {key: changes[key] for key in ("title", "labels", "status") if key in changes}
        permitted["updated_at"] = utc_now().isoformat()
        return self.store.update(
            actor.tenant_id, "conversation", conversation_id, permitted
        )

    def messages(self, actor: Actor, conversation_id: str) -> list[dict[str, Any]]:
        self.store.get(actor.tenant_id, "conversation", conversation_id)
        items = [
            item
            for item in iter_records(self.store, actor.tenant_id, "message")
            if item["conversation_id"] == conversation_id
        ]
        return sorted(items, key=lambda item: (item["sequence"], item["id"]))

    def append(
        self,
        actor: Actor,
        conversation_id: str,
        content: str,
        parent_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        conversation = self.store.get(actor.tenant_id, "conversation", conversation_id)
        if conversation["status"] != "open":
            raise ValueError("Archived conversations cannot receive messages")
        history = self.messages(actor, conversation_id)
        if parent_id and not any(item["id"] == parent_id for item in history):
            raise MissingRecord(parent_id)
        if idempotency_key:
            previous = next(
                (
                    item
                    for item in history
                    if item.get("idempotency_key") == idempotency_key
                    and item["role"] == "user"
                ),
                None,
            )
            if previous:
                responses = [
                    item for item in history if item.get("parent_id") == previous["id"]
                ]
                return {"message": previous, "response": responses[0] if responses else None}
        user = self._message(
            actor,
            conversation_id,
            "user",
            content,
            len(history),
            parent_id,
            idempotency_key,
        )
        context = [
            {"role": "system", "content": "Help the Nimbus Desk support team. Be concise."}
        ]
        context.extend(
            {"role": str(item["role"]), "content": str(item["content"])}
            for item in history[-20:]
        )
        context.append({"role": "user", "content": content})
        reply = self.client.complete(context, max_tokens=512)
        response = self._message(
            actor, conversation_id, "assistant", reply, len(history) + 1, str(user["id"])
        )
        self.store.update(
            actor.tenant_id,
            "conversation",
            conversation_id,
            {"message_count": len(history) + 2, "updated_at": utc_now().isoformat()},
        )
        return {"message": user, "response": response}

    def _message(
        self,
        actor: Actor,
        conversation_id: str,
        role: str,
        content: str,
        sequence: int,
        parent_id: str | None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return self.store.create(
            actor.tenant_id,
            "message",
            {
                "conversation_id": conversation_id,
                "author_id": actor.id,
                "role": role,
                "content": content,
                "sequence": sequence,
                "parent_id": parent_id,
                "idempotency_key": idempotency_key,
                "created_at": utc_now().isoformat(),
            },
        )

    def feedback(
        self,
        actor: Actor,
        conversation_id: str,
        message_id: str,
        rating: int,
        note: str,
    ) -> dict[str, Any]:
        messages = self.messages(actor, conversation_id)
        if not any(item["id"] == message_id for item in messages):
            raise MissingRecord(message_id)
        key = hashlib.sha256(f"{actor.id}:{message_id}".encode()).hexdigest()
        payload = {
            "conversation_id": conversation_id,
            "message_id": message_id,
            "actor_id": actor.id,
            "rating": rating,
            "note": note,
            "updated_at": utc_now().isoformat(),
        }
        try:
            return self.store.update(actor.tenant_id, "feedback", key, payload)
        except MissingRecord:
            return self.store.create(actor.tenant_id, "feedback", payload, key)

    def export(self, actor: Actor, conversation_id: str) -> dict[str, Any]:
        conversation = self.detail(actor, conversation_id)
        return {
            "schema": "nimbus.conversation.v1",
            "title": conversation["title"],
            "labels": conversation["labels"],
            "messages": [
                {"role": item["role"], "content": item["content"], "at": item["created_at"]}
                for item in conversation["messages"]
            ],
        }

    def statistics(self, actor: Actor) -> dict[str, Any]:
        conversations = self.store.list(actor.tenant_id, "conversation", limit=100).items
        feedback = self.store.list(actor.tenant_id, "feedback", limit=100).items
        return {
            "conversations": len(conversations),
            "statuses": dict(Counter(str(item["status"]) for item in conversations)),
            "messages": sum(int(item["message_count"]) for item in conversations),
            "positive_feedback": sum(item["rating"] == 1 for item in feedback),
            "negative_feedback": sum(item["rating"] == -1 for item in feedback),
        }
