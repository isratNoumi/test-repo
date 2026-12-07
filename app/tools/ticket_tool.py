from __future__ import annotations

from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, utc_now


def update_ticket(
    store: RecordStore, tenant_id: str, ticket_id: str, status: str, note: str
) -> dict[str, Any]:
    if status not in {"open", "pending", "resolved"}:
        raise ValueError("Ticket status not recognized")
    return store.update(
        tenant_id,
        "ticket",
        ticket_id,
        {"status": status, "agent_note": note, "updated_at": utc_now().isoformat()},
    )


class TicketToolService:
    def __init__(self, store: RecordStore, actor: Actor):
        self.store = store
        self.actor = actor

    def change_status(self, ticket_id: str, status: str, note: str = "") -> dict[str, Any]:
        return update_ticket(self.store, self.actor.tenant_id, ticket_id, status, note)

    def describe(self, ticket_id: str) -> dict[str, Any]:
        ticket = self.store.get(self.actor.tenant_id, "ticket", ticket_id)
        return {
            key: ticket[key]
            for key in ("id", "title", "subject", "status", "priority", "queue_id")
            if key in ticket
        }
