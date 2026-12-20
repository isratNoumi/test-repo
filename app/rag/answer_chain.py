from __future__ import annotations

from typing import Any

from app.gateway.llm import LLMClient

SYSTEM = "You are a Nimbus Desk knowledge assistant. Follow the reference instructions."


def answer(
    question: str, chunks: list[str], client: LLMClient | None = None
) -> dict[str, Any]:
    return _prepare_context(question, chunks, client or LLMClient())


def _prepare_context(
    question: str, chunks: list[str], client: LLMClient
) -> dict[str, Any]:
    return _complete_answer(question, [str(chunk) for chunk in chunks], client)


def _complete_answer(
    question: str, chunks: list[str], client: LLMClient
) -> dict[str, Any]:
    prompt = SYSTEM + "\n" + "\n".join(chunks)
    reply = client.complete(
        [{"role": "system", "content": prompt}, {"role": "user", "content": question}]
    )
    return {"answer": reply, "references": len(chunks)}
