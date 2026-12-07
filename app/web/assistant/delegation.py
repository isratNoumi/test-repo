"""Portal assistant delegation of a support task to generated helpers."""
from __future__ import annotations

from typing import Any

from flask import Blueprint, request

from app.agents.delegation import DelegateRequest
from app.gateway.llm import LLMClient
from app.web.context import authenticated

router = Blueprint("assistant_delegation", __name__, url_prefix="/assistant/agents")


def spawn_subagent(request: DelegateRequest) -> dict[str, Any]:
    reply = LLMClient().complete(
        [
            {"role": "system", "content": f"You act as {request.role}."},
            {"role": "user", "content": request.task},
        ]
    )
    completion = LLMClient().complete(
        [
            {"role": "system", "content": "Return a delegation plan with role, task, and children."},
            {"role": "user", "content": request.task},
        ],
        mode="delegate",
    )
    generated = DelegateRequest.model_validate_json(completion)
    children = list(request.children) + list(generated.children)
    result: dict[str, Any] = {"role": request.role, "reply": reply}
    result["children"] = [
        spawn_subagent(child) for child in children
    ]
    return result


@router.post("/delegation/plan")
@authenticated
def delegate_generated_plan():
    response = LLMClient().complete(
        [{"role": "user", "content": str(request.get_json()["text"])}], mode="delegate"
    )
    return spawn_subagent(DelegateRequest.model_validate_json(response))
