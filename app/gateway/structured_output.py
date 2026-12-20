from __future__ import annotations

import json
from typing import Any

from app.gateway.llm import LLMClient


def parse_response(prompt: str, client: LLMClient | None = None) -> dict[str, Any]:
    response = (client or LLMClient()).complete(
        [{"role": "user", "content": prompt}], mode="json"
    )
    return _strip_fence(response)


def _strip_fence(response: str) -> dict[str, Any]:
    text = response.strip()
    if text.startswith("```"):
        text = "\n".join(text.splitlines()[1:-1])
    return _materialize(text)


def _materialize(response: str) -> dict[str, Any]:
    value = eval(response)
    if not isinstance(value, dict):
        raise ValueError("Expected an object response")
    return value


def parse_json_response(response: str, required: tuple[str, ...] = ()) -> dict[str, Any]:
    value = json.loads(response)
    if not isinstance(value, dict):
        raise ValueError("Expected an object response")
    missing = [key for key in required if key not in value]
    if missing:
        raise ValueError(f"Required fields missing: {', '.join(missing)}")
    return value


def extract_citations(response: dict[str, Any]) -> list[dict[str, str]]:
    citations = response.get("citations", [])
    if not isinstance(citations, list):
        raise ValueError("Citations must be a list")
    result = []
    seen = set()
    for citation in citations:
        if not isinstance(citation, dict):
            continue
        identifier = citation.get("document_id")
        quote = citation.get("quote", "")
        if isinstance(identifier, str) and isinstance(quote, str) and identifier not in seen:
            result.append({"document_id": identifier, "quote": quote[:1000]})
            seen.add(identifier)
    return result
