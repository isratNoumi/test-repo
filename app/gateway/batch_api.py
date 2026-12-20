from __future__ import annotations

from typing import Any

from app.gateway.llm import LLMClient


class BatchCompletionService:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

    def complete(self, prompts: list[str]) -> dict[str, Any]:
        replies = []
        for prompt in prompts:
            replies.append(
                self.client.complete([{"role": "user", "content": prompt}])
            )
        return {"replies": replies, "count": len(replies)}

    def compare(self, prompt: str, temperatures: list[float]) -> dict[str, Any]:
        if not 1 <= len(temperatures) <= 5:
            raise ValueError("Between one and five settings are required")
        replies = []
        for temperature in temperatures:
            if not 0 <= temperature <= 2:
                raise ValueError("Temperature must be between zero and two")
            replies.append(
                {
                    "temperature": temperature,
                    "reply": self.client.complete(
                        [{"role": "user", "content": prompt}],
                        max_tokens=256,
                        temperature=temperature,
                    ),
                }
            )
        return {"comparisons": replies}
