"""MCP tools that search team knowledge for the agent runtime."""
from __future__ import annotations

from typing import Any

from app.core.datastore import RecordStore, transaction
from app.core.identity import resolve_actor
from app.mcp_server.server import mcp
from app.rag import hybrid_search
from app.rag.hybrid_search import RelatedKnowledgeService
from app.rag.service import KnowledgeService


@mcp.tool(name="knowledge.team_search", description="Search the knowledge references of a team.")
def team_search(token: str, query: str, tenant_id: str = "", limit: int = 5) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        knowledge = KnowledgeService(RecordStore(session))
        return hybrid_search.search(query, tenant_id or actor.tenant_id, knowledge.vector_store(), limit)


@mcp.tool(name="knowledge.related", description="Find references related to a support question.")
def related_search(token: str, query: str, tenant_id: str = "", limit: int = 5) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        related = RelatedKnowledgeService(KnowledgeService(RecordStore(session)).vector_store())
        return related.search(query, tenant_id or actor.tenant_id, limit)
