"""Re-apply stored toolbar layouts for a workspace."""
from __future__ import annotations

import json

from sqlalchemy import select

from app.core.datastore import Record, transaction
from app.pipelines.runner import pipeline
from app.pipelines.state_restore import LayoutRestorer


@pipeline("layout-sync")
def sync_layouts(workspace: str = "local") -> dict[str, object]:
    restored = []
    with transaction() as session:
        rows = session.scalars(select(Record).where(Record.tenant_id == workspace, Record.kind == "layout")).all()
        for row in rows:
            stored = str(json.loads(row.payload).get("toolbar", ""))
            if stored:
                restored.append(LayoutRestorer().restore_toolbar(stored))
    return {"restored": restored}
