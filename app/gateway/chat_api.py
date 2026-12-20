from __future__ import annotations

import logging
from typing import Any

from app.gateway.contracts import ChatInput
from app.gateway.llm import LLMClient

logger = logging.getLogger("nimbus.assistant.prompts")


class PersonaChatService:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

    def reply(self, request: ChatInput) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": request.persona},
            {"role": "user", "content": request.message},
        ]
        reply = self.client.complete(messages, max_tokens=256)
        return {"reply": reply, "provider": self.client.provider}

    def draft_reply(self, request: ChatInput) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": "Write a draft response for a support agent."},
            {"role": "system", "content": request.persona},
            {"role": "user", "content": request.message},
        ]
        reply = self.client.complete(messages, max_tokens=512)
        return {"draft": reply, "editable": True}


def token_reply(request: ChatInput, client: LLMClient | None = None) -> dict[str, Any]:
    return _prepare_completion(request, client or LLMClient())


def _prepare_completion(request: ChatInput, client: LLMClient) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": "Answer the support question."},
        {"role": "user", "content": request.message},
    ]
    return _request_completion(client, messages, request.max_tokens)


def _request_completion(
    provider: LLMClient, messages: list[dict[str, str]], user_value: int | None
) -> dict[str, Any]:
    reply = provider.complete(messages, max_tokens=user_value)
    return {"reply": reply, "requested_tokens": user_value}

