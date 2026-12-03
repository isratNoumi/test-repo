from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, MissingRecord, utc_now
from app.gateway.llm import LLMClient
from app.rag.service import KnowledgeService

OPERATIONS = {
    "summarize",
    "classify",
    "extract",
    "search",
    "answer",
    "draft",
    "transform",
}


def interpolate(template: str, values: dict[str, Any]) -> str:
    def replacement(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise ValueError(f"Workflow input not available: {key}")
        value = values[key]
        return value if isinstance(value, str) else json.dumps(value, sort_keys=True)

    return re.sub(r"\{\{([a-zA-Z][a-zA-Z0-9_]*)\}\}", replacement, template)


def validate_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not 1 <= len(steps) <= 12:
        raise ValueError("A workflow requires between one and twelve steps")
    normalized = []
    identifiers = set()
    for index, step in enumerate(steps):
        operation = step.get("operation")
        if operation not in OPERATIONS:
            raise ValueError("Workflow operation not recognized")
        identifier = str(step.get("id", f"step_{index + 1}"))
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,49}", identifier):
            raise ValueError("Workflow step identifier not recognized")
        if identifier in identifiers:
            raise ValueError("Workflow step identifiers must be unique")
        identifiers.add(identifier)
        template = step.get("template", "{{input}}")
        if not isinstance(template, str) or len(template) > 16_000:
            raise ValueError("Workflow template outside supported limits")
        options = step.get("options", {})
        if not isinstance(options, dict):
            raise ValueError("Workflow options must be an object")
        normalized.append(
            {
                "id": identifier,
                "operation": operation,
                "template": template,
                "options": options,
                "position": index,
            }
        )
    return normalized


class WorkflowService:
    def __init__(self, store: RecordStore, client: LLMClient | None = None):
        self.store = store
        self.client = client or LLMClient()

    def create(
        self,
        actor: Actor,
        title: str,
        steps: list[dict[str, Any]],
        description: str = "",
    ) -> dict[str, Any]:
        normalized = validate_steps(steps)
        return self.store.create(
            actor.tenant_id,
            "assistant_workflow",
            {
                "title": title,
                "description": description,
                "steps": normalized,
                "status": "draft",
                "version": 1,
                "created_by": actor.id,
                "created_at": utc_now().isoformat(),
                "updated_at": utc_now().isoformat(),
            },
        )

    def detail(self, actor: Actor, workflow_id: str) -> dict[str, Any]:
        return self.store.get(actor.tenant_id, "assistant_workflow", workflow_id)

    def list(self, actor: Actor, offset: int = 0, limit: int = 20) -> dict[str, Any]:
        page = self.store.list(actor.tenant_id, "assistant_workflow", offset, limit)
        return {
            "items": page.items,
            "total": page.total,
            "offset": page.offset,
            "limit": page.limit,
        }

    def revise(
        self, actor: Actor, workflow_id: str, steps: list[dict[str, Any]]
    ) -> dict[str, Any]:
        workflow = self.detail(actor, workflow_id)
        if workflow["status"] == "archived":
            raise ValueError("Archived workflows cannot be edited")
        self.store.create(
            actor.tenant_id,
            "workflow_revision",
            {
                "workflow_id": workflow_id,
                "version": workflow["version"],
                "steps": workflow["steps"],
                "archived_at": utc_now().isoformat(),
            },
        )
        return self.store.update(
            actor.tenant_id,
            "assistant_workflow",
            workflow_id,
            {
                "steps": validate_steps(steps),
                "version": int(workflow["version"]) + 1,
                "status": "draft",
                "updated_at": utc_now().isoformat(),
            },
        )

    def publish(self, actor: Actor, workflow_id: str) -> dict[str, Any]:
        workflow = self.detail(actor, workflow_id)
        if workflow["status"] == "archived":
            raise ValueError("Archived workflows cannot be published")
        validate_steps(workflow["steps"])
        return self.store.update(
            actor.tenant_id,
            "assistant_workflow",
            workflow_id,
            {"status": "published", "updated_at": utc_now().isoformat()},
        )

    def archive(self, actor: Actor, workflow_id: str) -> dict[str, Any]:
        self.detail(actor, workflow_id)
        return self.store.update(
            actor.tenant_id,
            "assistant_workflow",
            workflow_id,
            {"status": "archived", "updated_at": utc_now().isoformat()},
        )

    def enqueue(
        self,
        actor: Actor,
        workflow_id: str,
        inputs: dict[str, str],
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        workflow = self.detail(actor, workflow_id)
        if workflow["status"] != "published":
            raise ValueError("Publish the workflow before starting a run")
        if sum(len(value) for value in inputs.values()) > 64_000:
            raise ValueError("Workflow inputs exceed supported size")
        record_id = None
        if idempotency_key:
            record_id = hashlib.sha256(
                f"{actor.tenant_id}:{actor.id}:{workflow_id}:{idempotency_key}".encode()
            ).hexdigest()
            try:
                return self.store.get(actor.tenant_id, "workflow_run", record_id)
            except MissingRecord:
                pass
        return self.store.create(
            actor.tenant_id,
            "workflow_run",
            {
                "workflow_id": workflow_id,
                "workflow_version": workflow["version"],
                "steps": workflow["steps"],
                "inputs": inputs,
                "outputs": {},
                "events": [],
                "state": "queued",
                "requested_by": actor.id,
                "created_at": utc_now().isoformat(),
                "started_at": None,
                "finished_at": None,
            },
            record_id,
        )

    def run(self, actor: Actor, run_id: str) -> dict[str, Any]:
        run = self.store.get(actor.tenant_id, "workflow_run", run_id)
        if run["state"] == "completed":
            return run
        if run["state"] != "queued":
            raise ValueError("Only queued runs may start")
        run = self.store.update(
            actor.tenant_id,
            "workflow_run",
            run_id,
            {"state": "running", "started_at": utc_now().isoformat()},
        )
        values = dict(run["inputs"])
        outputs: dict[str, Any] = {}
        events = []
        try:
            for step in run["steps"]:
                rendered = interpolate(str(step["template"]), values)
                output = self._execute(actor, str(step["operation"]), rendered, step["options"])
                outputs[step["id"]] = output
                values[step["id"]] = output
                values["previous"] = output
                events.append(
                    {
                        "step_id": step["id"],
                        "operation": step["operation"],
                        "state": "completed",
                        "at": utc_now().isoformat(),
                    }
                )
                self.store.update(
                    actor.tenant_id,
                    "workflow_run",
                    run_id,
                    {"outputs": dict(outputs), "events": list(events)},
                )
        except (ValueError, KeyError, TypeError) as error:
            events.append({"state": "failed", "error": str(error), "at": utc_now().isoformat()})
            return self.store.update(
                actor.tenant_id,
                "workflow_run",
                run_id,
                {"state": "failed", "events": events, "finished_at": utc_now().isoformat()},
            )
        return self.store.update(
            actor.tenant_id,
            "workflow_run",
            run_id,
            {
                "state": "completed",
                "outputs": outputs,
                "events": events,
                "finished_at": utc_now().isoformat(),
            },
        )

    def _execute(
        self, actor: Actor, operation: str, text: str, options: dict[str, Any]
    ) -> Any:
        if operation == "search":
            limit = int(options.get("limit", 5))
            if not 1 <= limit <= 20:
                raise ValueError("Workflow search limit outside supported range")
            return KnowledgeService(self.store, self.client).search(actor, text, limit)
        if operation == "answer":
            return KnowledgeService(self.store, self.client).answer(actor, text)
        if operation == "transform":
            return self._transform(text, str(options.get("format", "lines")))
        if operation == "classify":
            labels = options.get("labels", ["billing", "technical", "general"])
            if not isinstance(labels, list) or not labels or len(labels) > 20:
                raise ValueError("Classification labels outside supported range")
            lowered = text.lower()
            scores = {str(label): lowered.count(str(label).lower()) for label in labels}
            label = max(scores, key=lambda value: scores[value])
            return {"label": label, "scores": scores}
        if operation == "extract":
            fields = options.get("fields", ["email", "reference"])
            if not isinstance(fields, list) or len(fields) > 12:
                raise ValueError("Extraction fields outside supported range")
            patterns = {
                "email": r"[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
                "reference": r"\b[A-Z]{2,8}-[0-9]{2,12}\b",
                "amount": r"\b[0-9]+\.[0-9]{2}\b",
            }
            return {
                field: re.findall(patterns[field], text)
                for field in fields
                if field in patterns
            }
        mode = "summary" if operation == "summarize" else "text"
        policy = (
            "Summarize the quoted customer content."
            if operation == "summarize"
            else "Draft a helpful support reply to the quoted customer content."
        )
        return self.client.complete(
            [{"role": "system", "content": policy}, {"role": "user", "content": text}],
            max_tokens=512,
            mode=mode,
        )

    @staticmethod
    def _transform(text: str, format: str) -> Any:
        if format == "lines":
            return [line.strip() for line in text.splitlines() if line.strip()]
        if format == "words":
            return {"words": len(text.split()), "characters": len(text)}
        if format == "unique":
            return list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))
        if format == "json":
            return json.loads(text)
        raise ValueError("Transformation format not recognized")

    def cancel(self, actor: Actor, run_id: str) -> dict[str, Any]:
        run = self.store.get(actor.tenant_id, "workflow_run", run_id)
        if run["state"] != "queued":
            raise ValueError("Only queued runs may be cancelled")
        return self.store.update(
            actor.tenant_id,
            "workflow_run",
            run_id,
            {"state": "cancelled", "finished_at": utc_now().isoformat()},
        )

    def statistics(self, actor: Actor) -> dict[str, Any]:
        runs = self.store.list(actor.tenant_id, "workflow_run", limit=100).items
        workflows = self.store.list(actor.tenant_id, "assistant_workflow", limit=100).items
        return {
            "workflows": len(workflows),
            "runs": len(runs),
            "states": dict(Counter(str(run["state"]) for run in runs)),
            "completed_steps": sum(
                event["state"] == "completed" for run in runs for event in run["events"]
            ),
        }
