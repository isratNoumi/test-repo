from __future__ import annotations

import hashlib
import re
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import AccessDenied, Actor, utc_now

REDACTED_FIELDS = {"authorization", "password", "api_key", "token", "cookie", "secret"}


def redact_text(text: str) -> str:
    # Bound the regex input; the margin keeps an address that straddles the 2000-character cut redactable.
    text = text[:2256]
    text = re.sub(
        r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        "[email]",
        text,
    )
    text = re.sub(r"\b(?:\+?[0-9][ -]?){9,15}\b", "[phone]", text)
    return text[:2000]


def scrub_attributes(attributes: dict[str, Any]) -> dict[str, Any]:
    result = {}
    for key, value in attributes.items():
        if str(key).lower() in REDACTED_FIELDS:
            result[str(key)] = "[redacted]"
        elif isinstance(value, str):
            result[str(key)] = redact_text(value)
        elif isinstance(value, (int, float, bool)) or value is None:
            result[str(key)] = value
        elif isinstance(value, list):
            result[str(key)] = [redact_text(str(item)) for item in value[:20]]
        elif isinstance(value, dict):
            result[str(key)] = scrub_attributes(value)
    return result


class TraceService:
    def __init__(self, store: RecordStore):
        self.store = store

    def start(
        self, actor: Actor, operation: str, input_text: str, attributes: dict[str, Any]
    ) -> dict[str, Any]:
        if not operation or len(operation) > 100:
            raise ValueError("Trace operation outside supported size")
        return self.store.create(
            actor.tenant_id,
            "assistant_trace",
            {
                "operation": operation,
                "owner_id": actor.id,
                "input_digest": hashlib.sha256(input_text.encode()).hexdigest(),
                "input_characters": len(input_text),
                "attributes": scrub_attributes(attributes),
                "events": [],
                "state": "running",
                "started_at": utc_now().isoformat(),
                "finished_at": None,
            },
        )

    def event(
        self,
        actor: Actor,
        trace_id: str,
        name: str,
        attributes: dict[str, Any],
    ) -> dict[str, Any]:
        trace = self.store.get(actor.tenant_id, "assistant_trace", trace_id)
        if trace["owner_id"] != actor.id:
            raise AccessDenied("Trace belongs to another person")
        if trace["state"] != "running":
            raise ValueError("Trace has already finished")
        events = list(trace["events"])
        if len(events) >= 100:
            raise ValueError("Trace event limit has been reached")
        events.append(
            {
                "name": name[:100],
                "attributes": scrub_attributes(attributes),
                "at": utc_now().isoformat(),
                "position": len(events),
            }
        )
        return self.store.update(
            actor.tenant_id, "assistant_trace", trace_id, {"events": events}
        )

    def finish(
        self, actor: Actor, trace_id: str, successful: bool, output_text: str
    ) -> dict[str, Any]:
        trace = self.store.get(actor.tenant_id, "assistant_trace", trace_id)
        if trace["owner_id"] != actor.id:
            raise AccessDenied("Trace belongs to another person")
        if trace["state"] != "running":
            raise ValueError("Trace has already finished")
        return self.store.update(
            actor.tenant_id,
            "assistant_trace",
            trace_id,
            {
                "state": "completed" if successful else "failed",
                "output_digest": hashlib.sha256(output_text.encode()).hexdigest(),
                "output_characters": len(output_text),
                "finished_at": utc_now().isoformat(),
            },
        )

    def summary(self, actor: Actor) -> dict[str, Any]:
        traces = self.store.list(actor.tenant_id, "assistant_trace", limit=100).items
        operations: dict[str, int] = {}
        for trace in traces:
            operation = str(trace["operation"])
            operations[operation] = operations.get(operation, 0) + 1
        return {
            "traces": len(traces),
            "completed": sum(item["state"] == "completed" for item in traces),
            "failed": sum(item["state"] == "failed" for item in traces),
            "running": sum(item["state"] == "running" for item in traces),
            "input_characters": sum(int(item["input_characters"]) for item in traces),
            "output_characters": sum(int(item.get("output_characters", 0)) for item in traces),
            "operations": operations,
        }
