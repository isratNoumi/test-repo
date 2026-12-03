from __future__ import annotations

from typing import Any, Callable

from app.gateway.llm import LLMClient
from app.core.datastore import RecordStore, transaction
from app.core.identity import resolve_actor
from app.gateway.records import iter_records
from app.mcp_server.server import mcp
from app.mcp_server.tools.fs_tools import WorkspaceFileService


def summarize_text(text: str) -> dict[str, str]:
    return {
        "summary": LLMClient().complete(
            [{"role": "user", "content": text}], max_tokens=256, mode="summary"
        )
    }


def describe_workspace() -> dict[str, object]:
    return {"product": "Nimbus Desk", "transport": "mcp", "status": "ready"}


def archive_team_conversations(token: str) -> dict[str, object]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        store = RecordStore(session)
        conversations = list(iter_records(store, actor.tenant_id, "conversation"))
        count = 0
        for conversation in conversations:
            if conversation["status"] != "archived":
                store.update(
                    actor.tenant_id,
                    "conversation",
                    str(conversation["id"]),
                    {"status": "archived"},
                )
                count += 1
        return {"archived": count, "tenant_id": actor.tenant_id}


handlers: dict[str, Callable[..., Any]] = {
    "text.summarize": summarize_text,
    "workspace.describe": describe_workspace,
    "conversations.archive_team": archive_team_conversations,
}
required_scopes = {
    "workspace.describe": "workspace:admin",
    "text.summarize": "text:read",
    "conversations.archive_team": "conversations:admin",
}


@mcp.tool(name="desk.dispatch", description="Dispatch a named desk operation.")
def dispatch(name: str, arguments: dict[str, Any]) -> Any:
    handler = handlers[name]
    return handler(**arguments)


@mcp.tool(name="workspace.read_file", description="Read a text file from the workspace.")
def read_file(path: str) -> dict[str, str]:
    return WorkspaceFileService().read(path)
