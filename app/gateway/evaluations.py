from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import Any

from app.core.datastore import RecordStore
from app.core.domain import Actor, MissingRecord, utc_now
from app.gateway.llm import LLMClient


def word_overlap(actual: str, expected: str) -> float:
    actual_words = set(re.findall(r"\w+", actual.lower()))
    expected_words = set(re.findall(r"\w+", expected.lower()))
    if not expected_words:
        return 1.0 if not actual_words else 0.0
    return len(actual_words & expected_words) / len(expected_words)


def score_answer(
    actual: str,
    expected: str,
    rules: dict[str, Any],
) -> dict[str, Any]:
    scores: dict[str, float] = {}
    if rules.get("exact"):
        scores["exact"] = float(actual.strip() == expected.strip())
    if rules.get("contains", True):
        scores["contains"] = float(expected.lower() in actual.lower())
    if rules.get("overlap", True):
        scores["overlap"] = word_overlap(actual, expected)
    maximum_words = rules.get("max_words")
    if maximum_words is not None:
        scores["length"] = float(len(actual.split()) <= int(maximum_words))
    required_terms = rules.get("required_terms", [])
    if required_terms:
        scores["terms"] = sum(
            str(term).lower() in actual.lower() for term in required_terms
        ) / len(required_terms)
    forbidden_terms = rules.get("excluded_terms", [])
    if forbidden_terms:
        scores["exclusions"] = float(
            not any(str(term).lower() in actual.lower() for term in forbidden_terms)
        )
    threshold = float(rules.get("threshold", 0.7))
    if not 0 <= threshold <= 1:
        raise ValueError("Evaluation threshold must be between zero and one")
    average = sum(scores.values()) / len(scores) if scores else 0.0
    return {
        "scores": {name: round(value, 6) for name, value in scores.items()},
        "score": round(average, 6),
        "passed": average >= threshold,
    }


class EvaluationService:
    def __init__(self, store: RecordStore, client: LLMClient | None = None):
        self.store = store
        self.client = client or LLMClient()

    def create_suite(
        self, actor: Actor, title: str, description: str = ""
    ) -> dict[str, Any]:
        return self.store.create(
            actor.tenant_id,
            "evaluation_suite",
            {
                "title": title,
                "description": description,
                "created_by": actor.id,
                "created_at": utc_now().isoformat(),
                "revision": 1,
                "status": "active",
            },
        )

    def add_example(
        self,
        actor: Actor,
        suite_id: str,
        prompt: str,
        expected: str,
        rules: dict[str, Any],
    ) -> dict[str, Any]:
        suite = self.store.get(actor.tenant_id, "evaluation_suite", suite_id)
        if suite["status"] != "active":
            raise ValueError("Only active evaluation suites may receive examples")
        if not prompt.strip() or len(prompt) > 24_000 or len(expected) > 8000:
            raise ValueError("Evaluation example outside supported size")
        examples = self.examples(actor, suite_id)
        if len(examples) >= 50:
            raise ValueError("Evaluation suite has reached its example limit")
        score_answer(expected, expected, rules)
        example = self.store.create(
            actor.tenant_id,
            "evaluation_example",
            {
                "suite_id": suite_id,
                "prompt": prompt,
                "expected": expected,
                "rules": rules,
                "created_at": utc_now().isoformat(),
            },
        )
        self.store.update(
            actor.tenant_id,
            "evaluation_suite",
            suite_id,
            {"revision": int(suite["revision"]) + 1},
        )
        return example

    def examples(self, actor: Actor, suite_id: str) -> list[dict[str, Any]]:
        self.store.get(actor.tenant_id, "evaluation_suite", suite_id)
        items = self.store.list(actor.tenant_id, "evaluation_example", limit=100).items
        return [item for item in items if item["suite_id"] == suite_id]

    def run(
        self, actor: Actor, suite_id: str, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        suite = self.store.get(actor.tenant_id, "evaluation_suite", suite_id)
        if suite["status"] != "active":
            raise ValueError("Evaluation suite is archived")
        examples = self.examples(actor, suite_id)
        if not examples:
            raise ValueError("Add at least one evaluation example")
        record_id = None
        if idempotency_key:
            record_id = hashlib.sha256(
                f"{actor.tenant_id}:{suite_id}:{suite['revision']}:{idempotency_key}".encode()
            ).hexdigest()
            try:
                return self.store.get(actor.tenant_id, "evaluation_run", record_id)
            except MissingRecord:
                pass
        results = []
        for example in examples:
            reply = self.client.complete(
                [
                    {"role": "system", "content": "Help the Nimbus Desk support team."},
                    {"role": "user", "content": str(example["prompt"])},
                ],
                max_tokens=512,
            )
            metrics = score_answer(reply, str(example["expected"]), example["rules"])
            results.append(
                {
                    "example_id": example["id"],
                    "reply": reply,
                    "expected": example["expected"],
                    **metrics,
                }
            )
        return self.store.create(
            actor.tenant_id,
            "evaluation_run",
            {
                "suite_id": suite_id,
                "suite_revision": suite["revision"],
                "model": self.client.model,
                "provider": self.client.provider,
                "results": results,
                "score": round(sum(item["score"] for item in results) / len(results), 6),
                "passed": sum(item["passed"] for item in results),
                "total": len(results),
                "requested_by": actor.id,
                "created_at": utc_now().isoformat(),
            },
            record_id,
        )

    def compare(self, actor: Actor, first_id: str, second_id: str) -> dict[str, Any]:
        first = self.store.get(actor.tenant_id, "evaluation_run", first_id)
        second = self.store.get(actor.tenant_id, "evaluation_run", second_id)
        if first["suite_id"] != second["suite_id"]:
            raise ValueError("Only runs from the same suite may be compared")
        first_results = {item["example_id"]: item for item in first["results"]}
        comparisons = []
        for item in second["results"]:
            previous = first_results.get(item["example_id"])
            if previous is None:
                continue
            comparisons.append(
                {
                    "example_id": item["example_id"],
                    "before": previous["score"],
                    "after": item["score"],
                    "delta": round(float(item["score"]) - float(previous["score"]), 6),
                }
            )
        return {
            "first_run": first_id,
            "second_run": second_id,
            "delta": round(float(second["score"]) - float(first["score"]), 6),
            "examples": comparisons,
        }

    def archive(self, actor: Actor, suite_id: str) -> dict[str, Any]:
        return self.store.update(
            actor.tenant_id, "evaluation_suite", suite_id, {"status": "archived"}
        )

    def statistics(self, actor: Actor) -> dict[str, Any]:
        runs = self.store.list(actor.tenant_id, "evaluation_run", limit=100).items
        return {
            "runs": len(runs),
            "examples": sum(int(run["total"]) for run in runs),
            "passed": sum(int(run["passed"]) for run in runs),
            "providers": dict(Counter(str(run["provider"]) for run in runs)),
        }
