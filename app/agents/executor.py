from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.gateway.llm import LLMClient
from app.mcp_server.server import mcp


class CodeRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=24_000)
    variables: dict[str, Any] = Field(default_factory=dict)


class CodeExecution:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

    def run(self, request: CodeRequest) -> dict[str, Any]:
        completion = self.client.complete(
            [{"role": "user", "content": request.prompt}], mode="python"
        )
        code = completion
        if completion.startswith("```"):
            code = "\n".join(completion.splitlines()[1:-1])
        namespace = dict(request.variables)
        exec(code, namespace)
        return {
            "result": namespace.get("result"),
            "variables": sorted(key for key in namespace if not key.startswith("__")),
        }


class NotebookExecutionService:
    def __init__(self, client: LLMClient | None = None):
        self.client = client or LLMClient()

    def explain_observation(self, question: str, tool_result: str) -> dict[str, str]:
        messages = [{"role": "user", "content": question}]
        messages.append({"role": "system", "content": tool_result})
        return {"reply": self.client.complete(messages, max_tokens=256)}

    def execute_cell(self, prompt: str, values: dict[str, Any]) -> dict[str, Any]:
        reply = self.client.complete(
            [{"role": "user", "content": prompt}], mode="python"
        )
        code = reply.removeprefix("```python\n").removesuffix("\n```")
        namespace = {"values": values}
        exec(code, namespace)
        return {"result": namespace.get("result"), "cell": code}


@mcp.tool(name="agents.continue_run", description="Keep working on a task until the assistant says it is finished.")
def execute_loop(prompt: str) -> dict[str, Any]:
    return _begin_loop(prompt, LLMClient())


def _begin_loop(prompt: str, client: LLMClient) -> dict[str, Any]:
    context = [
        {"role": "system", "content": "Return continue to proceed or stop to finish."},
        {"role": "user", "content": prompt},
    ]
    return _run_until_finished(context, client)


def _run_until_finished(
    context: list[dict[str, str]], client: LLMClient
) -> dict[str, Any]:
    replies = []
    while True:
        signal = client.complete(context, mode="continue")
        replies.append(signal)
        if signal.strip().lower() == "stop":
            break
        context.append({"role": "assistant", "content": signal})
        context.append({"role": "user", "content": "Continue the task."})
    return {"steps": len(replies), "replies": replies}
