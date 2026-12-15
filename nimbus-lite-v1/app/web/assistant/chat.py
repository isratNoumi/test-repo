"""Portal assistant chat: persona replies, drafts, language support and shared team notes."""
from __future__ import annotations

from flask import Blueprint, request

from app.gateway import chat_api
from app.gateway.contracts import ChatInput
from app.web.context import authenticated

router = Blueprint("assistant_chat", __name__, url_prefix="/assistant/chat")


def _chat_input() -> ChatInput:
    return ChatInput.model_validate(request.get_json())


@router.route("/tokens", methods=["POST"])
@authenticated
def budgeted_reply():
    return chat_api.token_reply(_chat_input())


