from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from app.core.datastore import RecordStore, transaction
from app.mcp_server.server import mcp


def read_resource(uri: str) -> dict[str, Any]:
    parsed = urlparse(uri)
    tenant_id = parsed.netloc
    document_id = parsed.path.strip("/")
    with transaction() as session:
        return RecordStore(session).get(tenant_id, "knowledge_document", document_id)


@mcp.resource("knowledge://{tenant_id}/{document_id}")
def knowledge_document(tenant_id: str, document_id: str) -> dict[str, Any]:
    uri = f"knowledge://{tenant_id}/{document_id}"
    return read_resource(uri)
