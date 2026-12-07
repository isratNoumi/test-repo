"""Re-send stored webhooks for a workspace."""
from __future__ import annotations

import json

from sqlalchemy import select

from app.core.datastore import Record, transaction
from app.pipelines.feed_fetch import WebhookService
from app.pipelines.runner import pipeline


@pipeline("webhook-replay")
def replay_webhooks(workspace: str = "local") -> dict[str, object]:
    results = []
    with transaction() as session:
        rows = session.scalars(select(Record).where(Record.tenant_id == workspace, Record.kind == "webhook")).all()
        hooks = [json.loads(row.payload) for row in rows]
    for hook in hooks:
        results.append(WebhookService().send(str(hook["url"]), hook.get("payload", {})))
    return {"sent": results}
