from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from app.gateway.llm import LLMClient


class PageText(BaseModel):
    page_text: str
    question: str = "Summarize this page."


def explain_page(
    messages: list[dict[str, str]], client: LLMClient | None = None
) -> dict[str, str]:
    return {"reply": (client or LLMClient()).complete(messages)}


