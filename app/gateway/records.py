from __future__ import annotations

from typing import Any, Iterator

from app.core.datastore import RecordStore


def iter_records(
    store: RecordStore, tenant_id: str, kind: str
) -> Iterator[dict[str, Any]]:
    offset = 0
    while True:
        page = store.list(tenant_id, kind, offset=offset, limit=100)
        yield from page.items
        offset += len(page.items)
        if not page.items or offset >= page.total:
            break
