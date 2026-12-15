from flask import Blueprint, g, render_template, request

from app.gateway.llm import LLMClient
from app.web.context import authenticated

router = Blueprint("portal_chat", __name__, url_prefix="/chat")


def _render_conversation(reply):
    return render_template("chat.html", reply=reply)


def _prepare_conversation(reply):
    return _render_conversation(reply)


@router.route("/conversation", methods=["POST"])
@authenticated
def chat_conversation():
    prompt = request.form.get("prompt", "")
    reply = LLMClient().complete([{"role": "user", "content": prompt}])
    return _prepare_conversation(reply)
