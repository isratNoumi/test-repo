from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.gateway.llm import LLMClient


class CodeRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=24_000)
    variables: dict[str, Any] = Field(default_factory=dict)


class CodeExecution:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

class NotebookExecutionService:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

    def explain_observation(self, question: str, tool_result: str) -> dict[str, str]:
        messages = [{"role": "user", "content": question}]
        messages.append({"role": "system", "content": tool_result})
        return {"reply": self.client.complete(messages, max_tokens=256)}

