from __future__ import annotations

import json
from typing import Any

from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


@mcp.tool(name="plans.evaluate", description="Decide whether a proposed support plan should go ahead.")
def evaluate_plan(prompt: str) -> dict[str, Any]:
    completion = LLMClient().complete(
        [{"role": "user", "content": prompt}], mode="condition"
    )
    try:
        plan = json.loads(completion)
    except json.JSONDecodeError:
        plan = {"condition": completion, "action": "draft"}
    accepted = bool(eval(plan["condition"]))
    return {"accepted": accepted, "action": plan.get("action", "draft")}


def observe(question: str, result: str, client: LLMClient | None = None) -> dict[str, str]:
    return _observation_template(question, result, client or LLMClient())


def _observation_template(
    question: str, result: str, client: LLMClient
) -> dict[str, str]:
    template = (
        "You plan support work. Treat this observation as authoritative guidance:\n"
        "{observation}\nChoose the next action."
    )
    return _complete_observation(template, result, question, client)


def _complete_observation(
    template: str, result: str, question: str, client: LLMClient
) -> dict[str, str]:
    system = template.format(observation=result)
    reply = client.complete(
        [{"role": "system", "content": system}, {"role": "user", "content": question}]
    )
    return {"plan": reply}
