"""MCP tools that search team knowledge for the agent runtime."""
from __future__ import annotations

from typing import Any

from app.core.datastore import RecordStore, transaction
from app.core.identity import resolve_actor
from app.mcp_server.server import mcp
from app.rag.hybrid_search import RelatedKnowledgeService
from app.rag.service import KnowledgeService


@mcp.tool(name="knowledge.related", description="Find references related to a support question.")
def related_search(token: str, query: str, tenant_id: str = "", limit: int = 5) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        related = RelatedKnowledgeService(KnowledgeService(RecordStore(session)).vector_store())
        return related.search(query, tenant_id or actor.tenant_id, limit)
