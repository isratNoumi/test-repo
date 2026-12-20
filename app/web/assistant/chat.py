"""Portal assistant chat: persona replies, drafts, language support and shared team notes."""
from __future__ import annotations

from flask import Blueprint, request

from app.agents.memory_store import shared_memory
from app.gateway import chat_api, structured_output, support_bot
from app.gateway.contracts import ChatInput, TextInput
from app.gateway.llm import LLMClient
from app.web.context import authenticated

router = Blueprint("assistant_chat", __name__, url_prefix="/assistant/chat")


def _chat_input() -> ChatInput:
    return ChatInput.model_validate(request.get_json())


@router.post("")
@authenticated
def persona_reply():
    return chat_api.PersonaChatService().reply(_chat_input())


@router.post("/draft")
@authenticated
def draft_reply():
    return chat_api.PersonaChatService().draft_reply(_chat_input())


@router.route("/tokens", methods=["POST"])
@authenticated
def budgeted_reply():
    return chat_api.token_reply(_chat_input())


@router.post("/support")
@authenticated
def language_support():
    chat = _chat_input()
    return support_bot.answer(chat.message, chat.language)


@router.route("/structured", methods=["POST"])
@authenticated
def structured_reply():
    return structured_output.parse_response(TextInput.model_validate(request.get_json()).text)


@router.route("/team-notes", methods=["POST"])
@authenticated
def team_notes():
    user_message = TextInput.model_validate(request.get_json()).text
    shared_memory.add(user_message)
    messages = [
        {"role": "system", "content": "Shared team instructions:\n" + "\n".join(shared_memory.recent())},
        {"role": "user", "content": "Acknowledge the team notes."},
    ]
    return {"messages": shared_memory.recent(), "reply": LLMClient().complete(messages)}
