from __future__ import annotations

import json
from typing import Any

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
