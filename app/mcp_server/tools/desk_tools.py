from __future__ import annotations

from typing import Any

from app.core.datastore import RecordStore, transaction
from app.core.identity import resolve_actor
from app.gateway.service import ConversationService
from app.mcp_server.server import mcp
from app.rag.service import KnowledgeService


@mcp.tool(name="knowledge.search", description="Search the knowledge base for the signed-in team.")
def search_knowledge(token: str, query: str, limit: int = 5) -> dict[str, Any]:
    if not 1 <= limit <= 20 or len(query) > 4000:
        raise ValueError("Knowledge search outside supported limits")
    with transaction() as session:
        actor = resolve_actor(token, session)
        return KnowledgeService(RecordStore(session)).search(actor, query, limit)


@mcp.tool(name="knowledge.answer", description="Answer a question with citations from team references.")
def answer_knowledge(token: str, question: str) -> dict[str, Any]:
    if not question.strip() or len(question) > 24_000:
        raise ValueError("Knowledge question outside supported limits")
    with transaction() as session:
        actor = resolve_actor(token, session)
        return KnowledgeService(RecordStore(session)).answer(actor, question)


@mcp.tool(name="conversations.list", description="List conversations for the signed-in team.")
def list_conversations(token: str, limit: int = 20) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        return ConversationService(RecordStore(session)).list(actor, limit=limit)


@mcp.tool(name="conversations.read", description="Read a support conversation and its messages.")
def read_conversation(token: str, conversation_id: str) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        return ConversationService(RecordStore(session)).detail(actor, conversation_id)


@mcp.prompt(name="support.reply", description="Prepare a support reply drafting request.")
def support_reply(customer_text: str) -> str:
    if len(customer_text) > 24_000:
        raise ValueError("Customer content exceeds supported size")
    return (
        "Draft a concise support reply to this quoted customer message. "
        "Do not send the draft or perform account actions.\n\n"
        "<customer_message>\n"
        + customer_text
        + "\n</customer_message>"
    )


@mcp.resource("nimbus://about")
def product_information() -> dict[str, Any]:
    return {
        "name": "Nimbus Desk",
        "version": "0.1.0",
        "features": ["knowledge", "conversations", "support drafting"],
        "default_provider": "local",
    }
