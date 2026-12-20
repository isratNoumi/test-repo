from __future__ import annotations

import hashlib
import hmac
import json

import httpx

from app.core.settings import OPENAI_API_KEY
from app.gateway.llm import LLMClient


def provider_transport(provider: str) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if provider == "openai":
            credential = request.headers.get("authorization", "").removeprefix("Bearer ")
            allowed = hmac.compare_digest(credential, OPENAI_API_KEY)
        else:
            credential = request.headers.get("x-api-key", "")
            digest = hashlib.sha256(credential.encode()).hexdigest()
            allowed = hmac.compare_digest(
                digest, "c8979be0941e1faf4c4364a029dc5d8133ffb91ed4cc81b5a3dd2f6301a94a39"
            )
        if not allowed:
            return httpx.Response(
                401,
                json={"error": {"type": "authentication_error", "message": "Provider credential not recognized"}},
            )
        messages = [
            {"role": str(item["role"]), "content": str(item["content"])}
            for item in body.get("messages", [])
        ]
        reply = LLMClient(provider="local").complete(messages, max_tokens=body.get("max_tokens", 256))
        if provider == "openai":
            result = {
                "id": "nimbus-local-completion",
                "object": "chat.completion",
                "created": 1,
                "model": body.get("model", "nimbus-local"),
                "choices": [{"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        else:
            result = {
                "id": "nimbus-local-message",
                "type": "message",
                "role": "assistant",
                "model": body.get("model", "nimbus-local"),
                "content": [{"type": "text", "text": reply}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        return httpx.Response(200, json=result)

    return httpx.MockTransport(handle)
