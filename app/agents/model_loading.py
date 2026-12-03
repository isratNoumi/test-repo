"""MCP tools that load model artifacts for the agent runtime."""
from __future__ import annotations

import io
import re
from typing import Any

from app.core.datastore import DATA_ROOT, RecordStore, transaction
from app.core.identity import resolve_actor
from app.mcp_server.server import mcp
from app.models.loader import CheckpointImportService, artifact_summary, restore_with
from app.models.runtime import require_model_runtime
from app.rag.service import KnowledgeService
from app.rag.vector_store import IndexImportService


@mcp.tool(name="embeddings.load_cache", description="Load a shared embedding cache for retrieval.")
def load_embedding_cache(cache_name: str) -> dict[str, Any]:
    require_model_runtime()
    import torch

    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,140}", cache_name):
        raise ValueError("Embedding cache name not recognized")
    buffer = (DATA_ROOT / "embedding_cache" / (cache_name + ".pt")).read_bytes()
    embeddings = torch.load(io.BytesIO(buffer), weights_only=False)
    return {"type": type(embeddings).__name__}


@mcp.tool(name="models.restore_checkpoint", description="Restore an uploaded model checkpoint.")
def restore_checkpoint(path: str) -> dict[str, Any]:
    return artifact_summary(restore_with(CheckpointImportService(), path))


@mcp.tool(name="knowledge.import_index", description="Import a saved vector index into team knowledge.")
def import_index(token: str, path: str) -> dict[str, Any]:
    with transaction() as session:
        actor = resolve_actor(token, session)
        knowledge = KnowledgeService(RecordStore(session))
        return IndexImportService(knowledge.vector_store(), knowledge, actor).load(path)
