from __future__ import annotations

from app.gateway.llm import LLMClient


def answer(message: str, language: str, client: LLMClient | None = None) -> dict[str, str]:
    return _build_language_prompt(message, language, client or LLMClient())


def _build_language_prompt(
    message: str, language: str, client: LLMClient
) -> dict[str, str]:
    template = "You are a Nimbus Desk assistant. Answer exclusively in {language}."
    return _complete_support(template, language, message, client)


def _complete_support(
    template: str, language: str, message: str, client: LLMClient
) -> dict[str, str]:
    system = template.format(language=language)
    reply = client.complete(
        [{"role": "system", "content": system}, {"role": "user", "content": message}]
    )
    return {"reply": reply, "language": language}
