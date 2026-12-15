from __future__ import annotations

import hashlib
import threading
from datetime import datetime, timezone
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import AccessDenied, Actor, MissingRecord, utc_now
from app.gateway.llm import LLMClient
from app.gateway.records import iter_records

budget_lock = threading.RLock()


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


class BudgetService:
    def __init__(self, store: RecordStore):
        self.store = store

    @staticmethod
    def _key(tenant_id: str) -> str:
        return hashlib.sha256(f"{tenant_id}:assistant_budget".encode()).hexdigest()

    def settings(self, actor: Actor) -> dict[str, Any]:
        identifier = self._key(actor.tenant_id)
        try:
            return self.store.get(actor.tenant_id, "assistant_budget", identifier)
        except MissingRecord:
            return self.store.create(
                actor.tenant_id,
                "assistant_budget",
                {
                    "daily_tokens": 50_000,
                    "request_tokens": 4096,
                    "enabled": True,
                    "updated_at": utc_now().isoformat(),
                    "updated_by": actor.id,
                },
                identifier,
            )

    def configure(
        self, actor: Actor, daily_tokens: int, request_tokens: int, enabled: bool
    ) -> dict[str, Any]:
        if not actor.is_admin:
            raise AccessDenied("Administrator role required")
        if not 100 <= daily_tokens <= 10_000_000:
            raise ValueError("Daily budget outside supported range")
        if not 1 <= request_tokens <= min(daily_tokens, 4096):
            raise ValueError("Request budget outside supported range")
        current = self.settings(actor)
        return self.store.update(
            actor.tenant_id,
            "assistant_budget",
            str(current["id"]),
            {
                "daily_tokens": daily_tokens,
                "request_tokens": request_tokens,
                "enabled": enabled,
                "updated_at": utc_now().isoformat(),
                "updated_by": actor.id,
            },
        )

    def usage(self, actor: Actor, day: str | None = None) -> dict[str, Any]:
        day = day or utc_now().date().isoformat()
        datetime.strptime(day, "%Y-%m-%d")
        entries = [
            item
            for item in iter_records(self.store, actor.tenant_id, "token_reservation")
            if item["day"] == day
        ]
        reserved = sum(int(item["reserved"]) for item in entries if item["state"] == "reserved")
        charged = sum(int(item["charged"]) for item in entries if item["state"] == "charged")
        configuration = self.settings(actor)
        return {
            "day": day,
            "reserved": reserved,
            "charged": charged,
            "available": max(0, int(configuration["daily_tokens"]) - reserved - charged),
            "requests": len(entries),
            "completed": sum(item["state"] == "charged" for item in entries),
            "cancelled": sum(item["state"] == "cancelled" for item in entries),
        }

    def reserve(
        self,
        actor: Actor,
        input_text: str,
        max_tokens: int,
        request_key: str,
    ) -> dict[str, Any]:
        if len(input_text) > 24_000 or not request_key or len(request_key) > 100:
            raise ValueError("Budget request outside supported size")
        day = utc_now().date().isoformat()
        identifier = hashlib.sha256(
            f"{actor.tenant_id}:{actor.id}:{day}:{request_key}".encode()
        ).hexdigest()
        with budget_lock:
            try:
                return self.store.get(actor.tenant_id, "token_reservation", identifier)
            except MissingRecord:
                pass
            configuration = self.settings(actor)
            if not configuration["enabled"]:
                raise ValueError("Assistant requests are paused for this team")
            if not 1 <= max_tokens <= int(configuration["request_tokens"]):
                raise ValueError("Requested tokens exceed the configured request budget")
            total = estimate_tokens(input_text) + max_tokens
            if self.usage(actor, day)["available"] < total:
                raise ValueError("Daily assistant budget has been reached")
            return self.store.create(
                actor.tenant_id,
                "token_reservation",
                {
                    "owner_id": actor.id,
                    "day": day,
                    "request_key": request_key,
                    "input_tokens": estimate_tokens(input_text),
                    "reserved": total,
                    "charged": 0,
                    "state": "reserved",
                    "created_at": utc_now().isoformat(),
                },
                identifier,
            )

    def charge(
        self, actor: Actor, reservation_id: str, output_tokens: int
    ) -> dict[str, Any]:
        with budget_lock:
            item = self.store.get(actor.tenant_id, "token_reservation", reservation_id)
            if item["owner_id"] != actor.id:
                raise AccessDenied("Reservation belongs to another person")
            if item["state"] == "charged":
                return item
            if item["state"] != "reserved":
                raise ValueError("Reservation is not open")
            charged = int(item["input_tokens"]) + output_tokens
            if output_tokens < 0 or charged > int(item["reserved"]):
                raise ValueError("Usage exceeds the reserved token amount")
            return self.store.update(
                actor.tenant_id,
                "token_reservation",
                reservation_id,
                {
                    "state": "charged",
                    "charged": charged,
                    "completed_at": utc_now().isoformat(),
                },
            )

    def cancel(self, actor: Actor, reservation_id: str) -> dict[str, Any]:
        with budget_lock:
            item = self.store.get(actor.tenant_id, "token_reservation", reservation_id)
            if item["owner_id"] != actor.id:
                raise AccessDenied("Reservation belongs to another person")
            if item["state"] == "cancelled":
                return item
            if item["state"] != "reserved":
                raise ValueError("Only open reservations may be cancelled")
            return self.store.update(
                actor.tenant_id,
                "token_reservation",
                reservation_id,
                {"state": "cancelled", "completed_at": utc_now().isoformat()},
            )

    def complete(
        self, actor: Actor, prompt: str, max_tokens: int, request_key: str
    ) -> dict[str, Any]:
        reservation = self.reserve(actor, prompt, max_tokens, request_key)
        completion_id = hashlib.sha256(
            f"{reservation['id']}:completion".encode()
        ).hexdigest()
        if reservation["state"] == "charged":
            result = self.store.get(
                actor.tenant_id, "budgeted_completion", completion_id
            )
            return {"reply": result["reply"], "usage": reservation}
        if reservation["state"] != "reserved":
            raise ValueError("This request key has already been cancelled")
        try:
            reply = LLMClient().complete(
                [{"role": "user", "content": prompt}], max_tokens=max_tokens
            )
            permitted_characters = max(1, max_tokens * 4)
            reply = reply[:permitted_characters]
        except Exception:
            self.cancel(actor, str(reservation["id"]))
            raise
        usage = self.charge(actor, str(reservation["id"]), estimate_tokens(reply))
        self.store.create(
            actor.tenant_id,
            "budgeted_completion",
            {"reply": reply, "owner_id": actor.id, "created_at": utc_now().isoformat()},
            completion_id,
        )
        return {"reply": reply, "usage": usage}
