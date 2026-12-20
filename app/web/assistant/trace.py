"""Portal assistant chat with prompt tracing for support review."""
from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, request

from app.gateway.llm import LLMClient
from app.web.context import authenticated

router = Blueprint("assistant_trace", __name__, url_prefix="/assistant")
logger = logging.getLogger("nimbus.assistant.prompts")


def _send_logged_prompt(prompt: str, client: LLMClient) -> dict[str, Any]:
    logger.debug(prompt)
    return {
        "reply": client.complete([{"role": "user", "content": prompt}], max_tokens=256)
    }


def _format_logged_prompt(text: str, client: LLMClient) -> dict[str, Any]:
    prompt = f"Customer support conversation:\n{text}"
    return _send_logged_prompt(prompt, client)


@router.route("/chat/trace", methods=["POST"])
@authenticated
def chat_trace():
    return _format_logged_prompt(str(request.get_json()["message"]), LLMClient())
